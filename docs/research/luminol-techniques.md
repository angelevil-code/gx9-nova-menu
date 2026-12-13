# Luminol（S5 V2.90）的 LUT 应用 + UI 叠加：读透 + 可移植清单

> 生成：2026-12-13 · 角色 `luminol-lut-tech` · 项目 NOVA-GX9
> 源码（只读）：`out/luminol/{README.md, src/}`；GX9 侧只读引用 `docs/LUT-PIPELINE.md`、`private/{osdplane,eglhook,keys-dead,style-source,vlog-lut}/`。
> **本文件在 `private/`，不进** `reports/`、`docs/`、`CURRENT.md`、`README.md`、`repo/`、`_todo.json`。
> **真机未跑**：Luminol 部分全部读自源码（可作为"上游实现"的强证据）；GX9 落点凡未在真机复算的一律标 **未证**。
> 等级沿用本仓约定：**A** = 源码行 / 字节级可复算；**B** = 强推断（结构同构，缺消费侧证据）；**C** = 猜测 / 未定位。

---

## 0. 一页纸：三个核心答案

| # | 问题 | 答复 | 级 |
|---|---|---|---|
| **①** | LUT 靠**改固件代码**还是**只写数据结构**？ | **以写数据为主，代码只补 3 个 4 字节 BL 调用点。** 数据侧只有三件事：①把 `0x08A9D47C+4`（Slot 1 指针）指向我们自己那块 2944 B 的 9³ `0xBEEF` 表；②置 `0x08A9D471[0..1]=1` + `0x08AA0CB6/0x08AA0CB9=1`；③**调原厂自己的** `lv_lut_apply(0x066AE6BC)(1,1,1)`。代码侧只挂 `0x066AE702 / 0x066AE7C4 / 0x066AE7DC` 三个**调用点**（不是函数体），用来在固件每次"重算 style 并覆盖槽指针"之前把它按住。**运行期 NAND 0 字节改动。** | **A** |
| **②** | UI 画在**自己的**缓冲还是**相机的**？ | **都不是"自己的"。它一个 EGLSurface 都没创建**；它 inline hook 了相机自己的 `eglSwapBuffers(0x064C3CDA)`，在**相机当前 draw surface** 上、在 present 之前的最后一刻用 OpenVG 画，画完把 13 个标量 + 4 个矩阵 + 原厂 paint **逆序全放回**。所以它既不是"自有平面"也不是"写帧缓冲"——是**寄生在呈现通路里**。**没有"冻结交换"**，只有重入锁 + 睡眠期短路标志；**退出恢复 = 停止绘制 + 强制一次重绘**，没有像素要擦。 | **A** |
| **③** | 进/退 UI 的"独占期"怎么设计？退出时恢复什么？ | 独占期靠**一个闸门 + 四重去重 + 200 ms 开窗**：只挂物理键轮询的 BL 调用点 `0x06642F5C`，它 `return 1` 就让原厂 `0x06642F60 cbnz r0` 跳过 MAIN/REP/ALT 三路原生分发；四个 `*_seq` 计数器保证一次物理事件只被消费一次；开面板后 200 ms 内吞掉 CENTER/SET/RIGHT，**按键一松立刻解窗**；快门 S1/S2 **故意放行**。退出时**不解钩**，只把 `visible` 置 0，下一 tick 闸门自己发现"没有 UI"就 `return 0` 交还原厂——**无状态交还**。真正退出时才恢复的是：LV LUT 的 Slot 1 指针、键/照片效果注册、钩子字节（按下标逐一还原原字节）。 | **A** |

**一句话**：Luminol 的稳定不是因为它"更小心"，而是因为它**把相机自己的函数当成唯一的执行者**——LUT 让固件的 apply 去推，UI 让固件的 swap 去送，键让固件的闸门去拦；我们三处都自己干，所以三处都会坏。

---

## 1. ① LUT：数据路径 + 3 个调用点补丁

### 1.1 它有两条车道，别混

| 车道 | 尺寸 | 谁执行 | 代码位置 |
|---|---|---|---|
| **取景 / HDMI 实时** | **9³**（729 节点，`0xBEEF` 打包，1472×u16 = **2944 B**） | 相机 ISP 的 3D-LUT 硬件 bank，由**原厂** `lv_lut_apply` 推 | `sdk/include/common/s5_lv_lut.h` 全文；`plugins/lut17.c:476-596` 烘表 |
| **JPEG 直出** | **17³ / 33³**（`.S5L` 文件里带，另存 YCbCr 2916/143748 B） | Core 的照片效果链（CDU/DAG），插件只注册一个 `process` 回调 | `plugins/lut17.c:5632-5645`（`photo_register`）、`:111-140`（`S5LLoadBuf`）|

`.S5L` 容器：magic `"S5L1"`、`flags bit0 = 带 0xBEEF 9³`、总长 = `0x40 + 2944 + (2916 或 143748)`（`lut17.c:29-39`）。名字必须 FAT32 8.3、放 `A:\LUT\`、`MAX_SD_LUTS = 256`（`:42`、`:1228`）。

> **要点**：真正"实时看到 LUT 变化"的是 **9³ 硬件表**，不是 17³。17³/33³ 是给我们自己烘 JPEG 用的。**这条对 GX9 直接成立**：GX9 的硬件表也是 729 节点 9³（`docs/LUT-PIPELINE.md:37,42,205`）。

### 1.2 数据侧：三个写 + 一个调用（全在 `s5_lv_lut.h`）

```c
/* 1) 建表并 clean D-Cache 后，把槽指针换成我们的缓冲（:173-182） */
/* 前提：beef_buf[0]==0xBEEF && beef_buf[1]==1（:102-104 beef_valid） */
    api->dcache_clean(beef_addr, S5_LV_BEEF9_BYTES);
    if (slot_ptrs[1] != beef_addr && slot_ptrs[1] != 0) st->saved_slot1 = slot_ptrs[1];
    slot_ptrs[1] = beef_addr;                 /* 0x08A9D47C + 4 */
}
/* 2) 让它必须重推（:155-171） */
dirty[0] = 1; dirty[1] = 1;                   /* 0x08A9D471, 0x08A9D472  LCD/HDMI force-push */
*(u8*)0x08AA0CB6 = 1; *(u8*)0x08AA0CB9 = 1;   /* LCD / HDMI dirty */
/* 3) 调原厂（:192-201） */
((void(*)(u32,u32,u32))0x066AE6BD)(1, 1, 1);  /* slot=1, lcd_en=1, hdmi_en=1；关时 (0,0,0) */
```

地址表（`s5_lv_lut.h:33-46`）：

| 符号 | 地址 | 含义 |
|---|---|---|
| `S5_FN_LV_LUT_APPLY` | `0x066AE6BD` | 原厂 `lv_lut_apply`（Thumb 置位） |
| `S5_VA_LV_SLOT_PTRS` | `0x08A9D47C` | `u32[8]`，Slot 1..4 的 `0xBEEF` 表指针（我们用 `[1]`） |
| `S5_VA_LV_FORCE_DIRTY` | `0x08A9D471` | `u8[2]`，LCD/HDMI 强制推送 |
| `S5_VA_LV_LCD_DIRTY` / `HDMI` | `0x08AA0CB6` / `0x08AA0CB9` | 脏标志 |
| `S5_VA_LV_DISP_MODE` | `0x08AA0CA7` | **`==2` 表示回放/自动回放**，否则取景 |
| `S5_VA_LV_SUPPRESS` | `0x08AA45B5` | `!=0` 时 `0x066B40B6` 会跳过 AVIO ViewAssist 设置 |
| `S5_VA_LV_PHOTO_STYLE` | `0x08CC1864` | 当前照片风格码 |

**关的顺序不能反**（`s5_lv_lut.h:26-27` 第 5 条警告）：先 `restore_slot1()` → 再 `mark_force_dirty()` → 再 `apply(0,0,0)`。若先把 `ADDR_LCD_VA_TYPE/ADDR_HDMI_VA_TYPE` 清零，`avio_plane_log_change (0x067BE050)` 会提前 return，**LUT 永远留着**。

### 1.3 代码侧：只有 3 个 4 字节 BL 补丁

`plugins/lut17.c:5617-5626`（注册时一次性装）：

```c
api->hook_bl(0x066AE702, lut17_lv_hlg_gate,   &s_id_hlg,   (void**)&s_next_hlg);   /* BL 0x066A2034 is_hlg_style */
api->hook_bl(0x066AE7C4, lut17_lv_style_gate, &s_id_style, (void**)&s_next_style); /* BL 0x066A07F4 is_vlog_style */
api->hook_bl(0x066AE7DC, lut17_lv_lut_apply_hook, &s_id_lv_apply, (void**)&s_next_lv_apply); /* BL 0x066AE6BC lv_lut_apply */
```

为什么是这三个、为什么是**调用点**而不是函数体：

- 这三个 BL 都在 `0x066AE6EC`（`lv_lut_update_all`）内部。**任何参数变化**（ISO/快门/光圈/WB/风格/模式盘）都会走 `0x0645CED6 → 0x0645A9B2 → 0x064526BA → 0x066AE6EC`，把 `0x08CC1864` 的 style 重算、把槽指针按 NVRAM 覆盖回默认（`s5_lv_lut.h:9-12`）。→ 不补这一刀，**一改参数 LUT 就掉**。
- `s5_lv_lut.h:14` 明写：**"NEVER global inline hook(0x066A07F4) which pollutes Playback/metering/ISO!"**。`is_vlog_style` 被回放/测光/ISO 共同调用，inline 挂函数体会污染全部调用者。这是上游踩过的坑，**也是我们最容易重犯的坑**（见 §6）。

三个 handler 的实际逻辑只有两类（`s5_lv_lut.h:247-333`）：

1. **两个门**：我们要 LUT 时直接 `return 0/1` 把固件的 style 判定按住（`on_hlg_gate` 返回 0、`on_style_gate` 返回 1），否则透传给 `s_next_fn`。
2. **apply 站点**：取景态 → 重绑槽 + 若 `pending_dirty/boot_sync` 就补一次 force_dirty，然后 `next_apply(1,1,1)`；**回放态（`disp_mode==2`）→ 无条件 `restore_slot1()`，可选 `next_apply(0,0,0)` 把 AVIO ViewAssist 也压掉**（`s5_lv_lut.h:320-333`）。

### 1.4 强度怎么调：**重烘 729 个节点，不是第二次硬件乘法**

`plugins/lut17.c:479-596` `rebuild_beef9_active()`：

- `pct == 100` → 直接 memcpy；
- `0 < pct < 100` → `alpha = (pct*256+50)/100`，逐节点在 **R/G/B 6-bit 空间**做 `(v*alpha + grid*inv + 128) >> 8` 线性混合，`grid = (i*63+4)>>3`；
- 混完 `dcache_clean(2944 B)` → `pending_dirty = 1`（`:522-524`）→ 下一次 apply 站点补 force_dirty。

代价：729 次乘加（微秒级），**零卡 I/O、零重新解析 `.VLT`**。JPEG 表同理，用 `ycbcr_raw` 当原件、`ycbcr` 当活动副本（`:598-`）。

节点位域（`lut17.c:512-513`）：`w0 = r6[5:0] | b6[5:0]<<6 | g6[3:0]<<12`，`w1[1:0] = g6[5:4]`；**顺序不是线性**，由 `BEEF9_SLOT_OFF[729]` 置换表给出（`:427`），8 子格 `125+100+100+80+100+80+80+64 = 729`。

### 1.5 回放 HOLD：我们最该抄的一条

`s5_lv_lut.h:277-333` + `:21-24` 注释，三件事同时做：

1. `disp_mode == 2` → **恢复原厂 Slot 1**（不叠）；
2. 若 `suppress_playback_va` → `next_apply(0,0,0)`，把 AVIO V-Log View Assist 也压掉；
3. 取景态回来时靠 `pending_dirty` 补推一次。

上游写明的收益：**消除 V-Log 回放双重 LUT、消除回放缩放时 AVIO 3D-LUT ON↔OFF 抖动**。→ 这正是我们"回放网格/回放闪"类问题的机制模板。

### 1.6 关机路径：只还 RAM

`plugins/lut17.c:4282-4295`：`S5_DEINIT_POWER_OFF` 分支**只**做 `restore_slot1()` + 清标志 + `dmb`；**不 sleep、不 join SMP、不 AVIO IPC、不 heap_free**。退出前还有 `:4336-4337` `sync_liveview_isp()` 作为常规路径的收尾。

---

## 2. ② UI 叠加：寄生在相机自己的 swap 里

### 2.1 它画在哪（结论先行）

**不是自有表面，不是帧缓冲直写，是"相机当前 EGL draw surface"。** 它连一个 `EGLSurface` 都没创建：

- 入口签名 `s5_ui_render_overlay(uint32_t dpy, uint32_t surf)`（`sdk/include/s5_ui_abi.h:395`）——`dpy/surf` 是**调用方传进来的**，不是它自己建的；
- 唯一调用者 `ui_hook_egl_swap()`，inline hook 了相机的 `eglSwapBuffers 0x064C3CDA`（`s5_ui_mgr.c:2752-2757` + 安装 `:2870`）；
- 全程只调 `s5_fw_vg_*`（OpenVG 路径 + 原厂 FDL 矢量字），**没有** `eglCreateWindowSurface`、**没有** mmap 帧缓冲、**没有** 任何 plane 描述符写入（全仓 grep `plane` 只命中 Y/C 平面语义与一条 `avio_plane_log_change` 的规避注释）。

绘制目标就是那一次 swap 即将 present 的那张图；换帧时它画的像素随上一帧一起消失。**这就是它"不需要擦除"的原因。**

### 2.2 进门前四重门禁（缺一条就必须跳过，不能降级硬画）

`s5_ui_render.c:1934-1971`：

| 门 | 判据 | 失败动作 |
|---|---|---|
| 1 | `s_render_busy` CAS 抢锁（`__sync_lock_test_and_set`） | `render_skip_cnt++`，直接 return（防重入/防别的核也进来） |
| 2 | `eglQueryAPI() == EGL_OPENVG_API` | SKIP_NOT_VG_API |
| 3 | `eglGetCurrentContext() != 0` | SKIP_NO_CTX |
| 4 | `eglGetCurrentSurface(EGL_DRAW)` 为 0 **或等于本 surf** | SKIP_SURF_MISMATCH |

另外 `s_render_closed` 在 1924/1947 各查一次（关机/休眠期短路）。

### 2.3 状态保存/恢复：18 项，逆序还原（这是"不弄坏相机"的核心）

保存（`:1987-2008`）：13 个标量 `VG_MASKING / SCISSORING / COLOR_TRANSFORM / MATRIX_MODE / BLEND_MODE / IMAGE_MODE / RENDERING_QUALITY / IMAGE_QUALITY / FILL_RULE / STROKE_JOIN_STYLE / STROKE_LINE_WIDTH(f32)` + 原厂 `VG_FILL_PATH`/`VG_STROKE_PATH` 两个 paint 句柄 + `VG_CLEAR_COLOR` + 4 个矩阵（`PATH_U2S / IMAGE_U2S / FILL_P2U / STROKE_P2U`）。

设置自己的一套（`:2035-2043`）：关 masking、关 scissoring、`BLEND_SRC_OVER`、`RENDERING_BETTER`…

画完**严格逆序**放回（`:2082-2104`），最后一行是 `vgSeti(VG_MATRIX_MODE, prev_mmode)`——**连矩阵模式都还给原厂**。

两个"顺序即安全"的细节：

1. **资源建不起来绝不先清屏**：`:2045-2052`，`ui_ensure_gpu_assets()` 失败就 `goto out_restore`，注释原文 `CRITICAL: If asset creation fails, abort BEFORE vgClear() so we NEVER black-screen!`。→ 我们历次"黑屏"里最典型的形态就是"先清黑、再崩在资源创建"。
2. **拿到 `VG_BAD_HANDLE_ERROR(0x1000)` 只复位自己的句柄缓存**（`:2076-2078`），不 `vgDestroy*`（见 §4 铁律 11）。

### 2.4 没有"冻结交换"

源码里没有任何 `eglSwapInterval(0)` / 交换挂起 / present 冻结。只有两个东西：

- `s_render_busy`：重入锁（同 tick 只允许一个渲染者）；
- `s_render_closed`：`s5_ui_render_shutdown()` 置 1（`:1002-1005`，纯 RAM 关机路径），`s5_ui_render_reset()` 置 0（`:997-1000`）。

**它是反过来的依赖**：S5 的 `eglSwapBuffers` 是**按需**的（不调 `commit_ui 0x0683291C` 就是 0 fps，`docs/guides/core-engineering.md:80`），所以 overlay 想更新就必须自己当"泵"：`ui_commit_now()` 50 ms 节流（`s5_ui_mgr.c:270-282`，`S5_UI_MIN_REFRESH_MS=50` 见 `s5_ui_abi.h:46`）。

### 2.5 退出恢复 = 不画 + 强制一次重绘

`s5_ui_mgr.c:1003-1022` `s5_ui_close()` 顺序：取消 key-learn → 递增 dialog seq → `save_cfg`（KV 落盘）→ `visible = 0` → diag 刷盘（见 §4.4）→ `ui_commit_now(1)`。

因为**从来没有持久像素**，"恢复"只需让相机再画一帧、而这帧不带我们的层。**没有要擦的缓冲，所以也就没有擦不干净的风险。**

> 反面教训：只要 UI 画在"自己的持久缓冲"或"帧缓冲"上，退出就必须擦；擦的时机、双缓冲、与相机重绘竞争，全都会变成事故源。

### 2.6 上下文生命周期（休眠/模式切换）

- hook `eglTerminate(0x064C111C)`：`s5_ui_on_egl_context_lost(dpy,0,1)` + 关掉打开的菜单/对话框 + 取消 key-learn，**严禁重入 `commit_ui`**（`s5_ui_mgr.c:2732-2750`，安装 `:2868`）。
- hook `eglDestroyContext(0x064C33EE)`：只在 `ctx` 匹配当前 `gpu_ctx` 时才让句柄失效（`:2727-2730`，安装 `:2869`）。
- 句柄绑 `(dpy, ctx, epoch)` 三元组；上下文失效后**只清本地记录，绝不对旧句柄 `vgDestroy*`**（`core-engineering.md:58` 铁律 11 的根因：DMP 新上下文从 slot 0 重分句柄，`vgSetPaint` 先减旧引用再验新句柄）。

---

## 3. ③ 键处理：一个闸门 + 四重去重 + 200 ms 开窗

### 3.1 只挂一个"闸门"，让原厂自己跳过三路分发

- 站点：`VA_PHYS_KEY_GATE_CALL = 0x06642F5C`（`s5_ui_mgr.c:34`），安装 `:2852`。
- 为什么这一处就够：它 `return 1` 后，原厂在 `0x06642F60` 是 `cbnz r0, 0x06642F82` —— **直接跳过 MAIN/REP/ALT 三路原生分发**（`s5_ui_mgr.c:2590` 注释原文）。
- 包从哪来：那个 0x58 B 输入包在**调用者栈上**（`sp+0x48`），C 拿不到 → 用一条 `naked` 汇编取地址再进 C（`:2623-2630`）：

```c
__attribute__((naked)) static void ui_hook_phys_poll_gate(void) {
    __asm__ volatile("add r0, sp, #0x48\n\t push {r4, lr}\n\t bl ui_hook_phys_gate_with_pkt\n\t pop {r4, pc}\n");
}
```

- 四路分发入口 `0x0663EB5A / 0x0663E87E / 0x0663FE34 / 0x0663E3A6` 也各自 inline 了一个"已被吃掉就拦"的壳（`:2705-2723`、安装 `:2864-2867`），纯粹为了**同一 tick 内四路都不穿透**。

### 3.2 一次物理事件只消费一次（四计数器）

`s5_ui_mgr.c:2633-2702`，四个变量互相配合：

| 变量 | 作用 |
|---|---|
| `s_poll_seq` | 每 tick +1（`s5_ui_init` 里置 1，`:2801`） |
| `s_last_consumed_seq` | 本 tick 已经被某条路径消费过 |
| `s_key_dispatched_seq` | 本 tick 已派发给插件键钩 |
| `s_hud_blocked_seq` | 本 tick 已被 HUD 吃掉 |

任一处理分支消费后**同时**把三个标记置成本 tick，后续分支（含四路分发壳）看到相等就 `return 1`。→ 这就是"方向键一次跳两格 / 长按连发穿透 / 同一个包被处理两次"的结构性解法。

### 3.3 开窗屏蔽 200 ms，且**松键即解窗**

- 进面板：`s_open_guard_until_ms = now + 200`（`:2328`），并把 `s_last_consumed_seq = s_poll_seq`（把"打开它的那一下"先记账）。
- 窗口内：`CENTER / SET / RIGHT` 直接吞（`:2655-2660`）。
- **关键**：`pkt` 全 0（键全松）就立刻 `s_open_guard_until_ms = 0`（`:2547-2559`）——不是傻等 200 ms，而是"你松手就算你的进入动作结束了"。

### 3.4 快门故意放行

`:2661-2667`：面板打开时遇到 S1/S2（半按/全按）**不消费**，`return 0` 让它走原生链路，注释原文："Pass shutter S1/S2 through so native menu exits back to Live View!"。→ 相机永远保留"按快门退出"这条原生逃生路径。

### 3.5 屏域掩码：每条键钩自带适用屏

`sdk/include/s5_key_abi.h:33-38`：

```
S5_KEY_SCOPE_LIVEVIEW (1<<0)  /* 0x08A9288C == 0x1001 且取景活跃 */
S5_KEY_SCOPE_MENU     (1<<1)  /* Main/Settings/Q.Menu/Setup/Busy */
S5_KEY_SCOPE_PLAYBACK (1<<2)  /* 回放 / 自动回放 */
S5_KEY_SCOPE_OTHER    (1<<3)  /* 转场 / 睡眠 / 未分类 */
```

派发前先 `s5_key_get_screen_state()` 取当前屏域，只派发给 `scope_mask` 匹配的钩子（`s5_key.c:682-708` 按 `priority` 降序、同优先级按注册序）。→ 回放里不会误触发取景键。

### 3.6 "独占期"的本质：**无状态交还**

`ui_intercept_phys_pkt()` 第一段（`:2649-2651`）：

```c
if (!g_ui_state.visible && !g_ui_state.dialog_open &&
    !s5_ui_has_active_huds() && !s5_key_has_active_hooks())
    return 0;   /* 什么都不做，交给原厂 */
```

退出时**不解钩、不重装**，只把 `visible = 0`；下一 tick 闸门自己判断"没 UI"就放行。钩子本身只在整个插件卸载/关机时才摘（§4.3）。→ 这避免了"退出瞬间解钩、重进再挂"的重入/竞态窗口。

---

## 4. ④ 安全边界：它到底动了什么、怎么收回去

### 4.1 "写不写固件代码"要分四层回答（混着说就会得出错误结论）

| 层 | 有没有写 | 证据 |
|---|---|---|
| **NAND / 固件镜像（运行期）** | **完全没有** | `loader/s5_devkit_loader.c:1-13` 头注释：「ZERO hardcoded UI / EGL / LUT / Menu / JPEG hooks in NAND … 100% of ALL feature hooks are installed dynamically at runtime … zero NAND reflashing!」 |
| 一次刷底座（装机时做过一次） | 有，但只改 `[03] program` + `[30] rootfs1`，装一个约 5 KB 引导器 | `docs/reference/abi-v3.md:12`（46/48 分区与官方 0 字节差异） |
| **RAM 里的指令字节** | **有：4 或 6 字节**，可 100% 还原 | `s5_hook.c:463-481` 存原字节；`:360-374` 写新分支；`:671-691` 写回 |
| 数据结构 | 有：LUT 槽指针/dirty、UI 状态、KV | §1、§2 |

所以准确的回答是：**"改 RAM 里的极少量指令字节 + 写相机自己的数据结构"，而不是"改固件"。** 上限：`128` 站点 / `256` 节点（`s5_hook.h:24-25`），`55` 个红线区间硬拦（`abi-v3.md:17`）。

### 4.2 它写代码时的 6 条护栏（我们该照做）

1. **优先 `hook_bl(调用点)`，不 inline 函数体**（`core-engineering.md:72`；典型反例就是 `0x066A07F4`，见 §1.3）。
2. **序言安全检查**：`ADR / LDR [PC] / B / CBZ-CBNZ / IT / TBB-TBH / POP{PC}` 一律拒绝，返回 `-5`（`s5_hook.c:173-203`）。
3. **对齐 4 字节走单次 32 位原子写**（`ldr.w pc,[pc,#0]` + 立即数），否则半字撕裂会拿到半条指令（`:361-363`、`:299-315`）。
4. **写后 DCCMVAC + DSB + ICIALLUIS/BPIALLIS 四核同步**（`:326-330`、loader 同款实现 `:36-48`）。
5. **蹦床池是固定的两块**：低 VA 4 KiB `@0x07204000`、高 VA 16 KiB `@0x879F7900`（`sdk/include/s5_memmap.h:49-61`），远跳一律经 `ldr.w pc` 中转。
6. **红线归一化**：高 VA 别名 `0x8______` 先减 `0x80000000` 再查红线，防止用别名绕过（`s5_hook.c:209-212`、`abi-v3.md:17`）。

### 4.3 残留恢复：四层，一层都不能省

1. **摘节点就还原字节**：只有链空了才把 `orig_bytes` 写回（`:671-695`）；摘中间节点只改链和 `*next_fn_slot`。
2. **按 owner 批量摘**：`s5_hook_remove_owner(slot)`（`:721-733`），插件卸载/回滚时自动清干净，插件自己**不该**在 `on_deinit` 里再 remove（`plugins/burst.c:274-276` 明确写了这条）。
3. **关机专用版**：`s5_hook_remove_all_poweroff()` 用**有界 trylock**（1024 tick）而不是阻塞锁，且 `zero dly_tsk`（`:713-719`）——关机路径里绝不能睡眠。
4. **被固件覆盖后自愈**（这条最值钱）：
   - `:408-419`：每次往已有站点 append 节点时，先比对 live 字节是否已变回原厂；是则重发 head 跳。
   - `s5_ui_mgr.c:2410-2445`：`05_postboot1` 是**开机后异步 DMA 载入**的，所以每 8 个心跳（约 80 ms）巡检一次序言 `0x4604B570`，发现被覆盖就重装（并有 `pb1_heal_cnt` 计数）。
   - `:2393-2397`：同一处还顺带 `devlink_poll_heal()` / `photo_poll_heal()`。
5. **开机熔断**：`S5BootGuard @0x07202000`，`consecutive_fail >= 2` 就进 `safe_mode` 不加载插件（`loader/s5_devkit_loader.c:144-152`，`s5_devkit_abi.h:53` `MAX_FAILS=2`）——**这是最后一道"退回原厂"的保险**。

### 4.4 卡 I/O 纪律：五条，全部有代码/文档支撑

1. **渲染/编码/中断热路径零卡 I/O**：`core-engineering.md:51` 铁律 4，根因写明"`eglSwapBuffers` 与 CDU 编码期间调用阻塞 SD 写盘会与回放切卡线程形成文件系统死锁，导致实机回放卡死"。
2. **热路径只写内存环形日志**（`0x07202040`），落盘只在：用户点 UI 按钮 / 关面板 / 关机前安全上下文。
3. **它自己的落盘门**：`if (g_ui_diag.need_flush && !s5_ui_is_rendering())` + `1500 ms` 节流（`s5_ui_mgr.c:1529-1538`）；关面板时再补一次（`:1019`）。
4. **LUT 诊断日志写死规则**：`plugins/lut17.c:4374-4375` 注释「NEVER called inside eglSwapBuffers / format_status! Only via explicit button click」；QEMU 测试有断言 `"A:\\LUT17.LOG" not in sd`（`tools/test_lut17_qemu.py:608-610`）。
5. **目录枚举非重入**：`dir_list` 回调里严禁再 `file_*`/`dir_list`，两阶段收集（`core-engineering.md:52`）。Luminol 的 LUT 目录扫描还整段推迟到开机第一个心跳（`lut17.c:5604-5613`），省 37 ms 启动。

---

## 5. 我们能抄哪三条（具体到地址 / 行）

### 5.0 三条，一句话各一条

1. **LUT：把"每帧在 apply 站点重写整段表"降级为"只在固件要覆盖它时补一刀 + 只改 8 字节签名让门闸重传"。**
2. **键：单一闸门截获 + 一次物理事件只消费一次 + 开面板 200 ms 开窗（松键即解窗）+ 快门放行。**
3. **UI：绝不自己开帧缓冲、绝不冻 swap；要么寄生在呈现通路最后一刻并全套保存/恢复状态，要么走独立 OSD 平面（GX9 有，且这是 Luminol 没有的更优路线）。**

### 5.1 完整对照表（Luminol 机制 → GX9 落点）

| # | Luminol 机制 | Luminol 位置 | GX9 对应物（来源） | 我们该改哪一行 / 装哪个钩子 | 级 | 风险 |
|---|---|---|---|---|---|---|
| **L1** | 槽指针间接：写 1 个 word 让固件读我们的表 | `s5_lv_lut.h:173-182` | **GX9 没有等价指针**：apply 自己算 `sec = image + 0x14E4`（`LUT-PIPELINE.md:515-518`） | **这条搬不过来。** GX9 的 3D 段是**内联**在每份 image 镜像里的，只能写内容，不能换指针 | A | — |
| **L2** | 只在 `update_all` 内部 3 个 BL 上补刀 | `lut17.c:5617-5626` | GX9 的"每次 develop 都重建 section"= `0x041C7E80`（`LUT-PIPELINE.md:48,205`），唯一相关调用 `0x041D0CBE bl 0x041C7E80`（`:928`） | **迁移方向**：把现在"在 apply 站点 `0x0403F31E`/`0x0403F7B6` 每帧写整段"改成"在 `0x041C7E80` 内部/之后补一刀写一次"。注意 GX9 只有 PS `0x0C` 分支才搬 729 节点（`:205`），**其它样式根本不用补** | A/B | 中 |
| **L3** | force_dirty 让固件必须重推 | `s5_lv_lut.h:155-171` | **GX9 有等价物**：`sec+0xB70` 8 B 签名，门闸 `0x0403E87E` 比签名决定传不传（`LUT-PIPELINE.md:205-208`） | **最便宜的一刀**：改完节点后把 `image+0x14E4+0xB70` 那 8 字节改掉（或把 `+0x008 mode` 置 7）。**写入量从 0xC20 降到 8 B**，且不需要每帧做 | A | 低 |
| **L4** | 回放 HOLD：`disp_mode==2` 一律还原、并把 VA 压到 (0,0,0) | `s5_lv_lut.h:277-333` | 我们 site B `0x0403F7B6` 的 relay **已经**"把 flags/value/mode 清 0，节点/签名/unit 不动"（`LUT-PIPELINE.md:463`） | **已经等价，不用抄**。唯一可加的是"顺带把 AVIO View Assist 也压掉"——GX9 上等价字段**未定位** | A | — |
| **L5** | 强度 = 重烘 729 节点（CPU 混合） | `lut17.c:479-596` | GX9 729 节点同在 RAM（`section+0x00C`，`LUT-PIPELINE.md:205`） | **直接可抄**：强度 0..100% → 在 6-bit 空间重算 729 节点 → 改 L3 的签名。**零卡 I/O、零重新解析 `.VLT`** | A | 低 |
| **L6** | 单闸门：一处 `return 1` 让原生三路分发全部跳过 | `s5_ui_mgr.c:2623-2630`（naked 取 `pkt=sp+0x48`）、`:2852`（安装） | GX9 键链：扫描 `0x041B58A6` → 唯一调用点 `0x041B5C12` → 发布口 `0x041B4EE4`；键字 `0x062191A8`；任务包装 `0x041B5BF4`（`keys-dead/NOTES.md:391-398`） | **抄结构不抄地址**：在 `0x041B5C12`（或 `0x041B4EE4`）装一个"返回即跳过"的闸门。**但 GX9 的包结构与 S5 完全不同，必须先探一枪**（现有 `probe_keypath.py` 可复用） | B | 中 |
| **L7** | 一次事件一次消费：四个 `*_seq` 计数器 | `s5_ui_mgr.c:2633-2702` | 与地址无关的纯逻辑 | **纯逻辑，直接抄**（`s_poll_seq / s_last_consumed_seq / s_key_dispatched_seq / s_hud_blocked_seq`） | A | 低 |
| **L8** | 开面板 200 ms 开窗 + **松键即解窗** | `s5_ui_mgr.c:2328`、`:2547-2559` | 无 | **纯逻辑，直接抄**：进面板置 `guard = now+200`；窗口内吞 CENTER/SET/RIGHT；`pkt == 0` 立即清零 | A | 低 |
| **L9** | 快门 S1/S2 故意放行 | `s5_ui_mgr.c:2661-2667` | 无 | **纯逻辑，直接抄**（保留"按快门退出"这条原生逃生路） | A | 低 |
| **L10** | 屏域掩码 `scope_mask` | `s5_key_abi.h:33-38` | GX9 屏域判定字段**未定位** | 先落"取景/回放"两档即可（回放态可用 `LUT-PIPELINE.md` 里 site B 的触发条件间接判） | B/C | 中 |
| **U1** | 寄生在 `eglSwapBuffers` 里画在相机当前 draw surface | `s5_ui_mgr.c:2752-2757`、`:2870` | **GX9 每帧不走 `eglSwapBuffers`**（`0x047F9C64` 全镜像 0 个 `bl` 调用者，`eglhook/NOTES.md:22-26`）；等价漏斗是 `0x0480A442`（我们已钩） | **保持钩漏斗 `0x0480A442`**，把 Luminol 的"四重门禁 + 18 项状态保存/恢复 + 先建资源后清屏"整套照搬 | A | 低 |
| **U2** | 重入锁 + `s_render_closed`，不冻结交换 | `s5_ui_render.c:1934-1945`、`:998-1005` | 无 | 纯逻辑，直接抄 | A | 低 |
| **U3** | 退出 = 不画 + 强制一次重绘 | `s5_ui_mgr.c:1003-1022` | GX9 的"请求重绘"入口**未定位**（S5 是 `commit_ui 0x0683291C`） | 若走 OSD 平面 → 不需要（硬件自己扫）；若走漏斗 → 需要一个"强制重绘"入口，**未定位** | C | 中 |
| **O1** | —（Luminol 没有这条路） | — | **GX9 有独立 OSD 平面**：显示影子块 `0x05EE5DE4 + idx*0x400`，控制字 `+0x1CC`（`0x10001C41` 常开）、源 `+0x220/+0x224/+0x228/+0x22C`、几何 `+0x244`；UI 平面在 `+0x190`/`+0x120`（`osdplane/NOTES.md:19-24,50-53`） | **比 Luminol 更适合 GX9**：把浮窗画进 OSD 平面，硬件自己叠在取景上——不碰取景帧缓冲、不冻 swap。**只写像素、不写描述符**（`osdplane/NOTES.md:333-338`）；按 W1→W2 分级写（`:321-331`） | 字段 A / 写 **未证** | 高 |

### 5.2 建议的落地顺序（按"信息增益 ÷ 风险"排）

1. **L3 + L5（改 8 字节签名 + 强度重烘）** —— 只写我们自己那一段数据，风险最低，且能直接验证"签名=重传开关"这个假设。
2. **L7 + L8 + L9（纯逻辑三件套）** —— 不碰任何地址，能立刻消掉"方向键一次两格 / 进入那一下被吃 / 按快门退不出"。
3. **L2（把写表从 apply 站点搬到 `0x041C7E80` 之后）** —— 收益大（离开每帧热路径），但要动 relay 结构，最后一档做。
4. **O1（OSD 平面浮窗）** —— 独立立项，先 `GX9PLB` 探针（`private/osdplane/out/GX9PLB.BIN`，5736 B，已 seal）。

### 5.3 一条最小验证实验（不用改代码，一次开机）

**假设**：GX9 的门闸 `0x0403E87E` 只按 `sec+0xB70` 的 8 字节签名决定"要不要重传 729 节点"，且 `byte3` 被忽略（`LUT-PIPELINE.md:205-208`）。

**做法**：现有 relay 改一行——**只把 `sec+0xB71` 的 1 个字节做 +1**，其它（flags/value/mode/节点）一律不动。
**判据**：若画面出现一次 LUT 重刷/色偏跳变 ⇒ 签名确实是重传开关，L3 成立；若完全无变化 ⇒ 门闸还有别的条件（例如 `mode==7` 或"模式表编程位"），回到三条件验证。
**风险**：低（写的是 8 字节签名，不碰节点、不碰控制字）。

---

## 6. 抄不了 / 抄了会坏的（以及一条勘误）

### 6.1 五条明确的"不要"

1. **不要 inline hook 整个函数体。** Luminol 自己在 `s5_lv_lut.h:14` 用全大写警告：`NEVER global inline hook(0x066A07F4) which pollutes Playback/metering/ISO!`——因为 `is_vlog_style` 被回放/测光/ISO 共用。**GX9 的同型风险**是 `0x0403E990`（apply）：它是回放和取景共用的提交入口，inline 它等于把两条链一起改。我们现在的做法（只挂 2 个调用点 `0x0403F31E`/`0x0403F7B6`）已经是正确形态，**不要"优化"成 inline**。
2. **不要自己开帧缓冲、不要自己冻 swap。** Luminol 全程没创建过一个 `EGLSurface`（§2.1），也没有任何 swap 冻结调用（§2.4）。我们历史上"黑屏 / 复位 / 卡死"的公共因子，恰恰是"写帧缓冲 + 装 swap 钩 + 自己跑读键任务"这三件一起做（`ROUTE-JUDGE.md:39,94` 已把这条写成 B 路线的失败模式）。
3. **不要"先清黑再建资源"。** `s5_ui_render.c:2045-2052` 的顺序是硬约束：资源建不起来必须在 `vgClear()` **之前**退出。
4. **不要对旧上下文句柄调 `vgDestroy*`。** DMP 在新上下文里从 slot 0 重分句柄（`core-engineering.md:58`），销毁旧句柄会误伤原厂对象。
5. **不要在 swap / 编码热路径写卡。** `core-engineering.md:51`（根因：与回放切卡线程形成 FS 死锁）+ `lut17.c:4374-4375` 的写死规则 + QEMU 断言三重。

### 6.2 一条勘误（对 `private/osdplane/NOTES.md:411`）

该行原文："**独立 OSD 平面确认存在**…—— 这就是 S5/Luminol 那条路，GX9 上也有。"

**"这就是 S5/Luminol 那条路"不准确，应更正为**：

- Luminol **不碰任何 AVIO/显示平面描述符**（全仓 `plane` 只命中 Y/C 平面语义 + 一条 `avio_plane_log_change` 的**规避**注释）；
- 它是在相机的 `eglSwapBuffers` 里往**当前 draw surface** 画，走的是 EGL/OpenVG surface 通路，不是 plane 编程；
- 所以 GX9 的 OSD 平面**不是"Luminol 的做法在 GX9 上的等价物"，而是一条 Luminol 没走过的、对我们更安全的替代路线**。

（`osdplane/NOTES.md` 的字段级结论 `+0x1CC / +0x220 / +0x244` 不受影响，仍是 A 级；受影响的只是"它等于 Luminol 做法"这句归纳。）

### 6.3 我们已经在做、不必回头抄的

- **回放不叠 LUT**：site B `0x0403F7B6` 的 relay 已"清 flags/value/mode"（`LUT-PIPELINE.md:463`），与 Luminol 的 HOLD 同效。→ 若"回放网格"仍在，**大概率不是 LUT 叠加这条**，得另找（未证）。
- **apply 站点只挂调用点**：与 Luminol 的 `hook_bl` 选择准则一致（`core-engineering.md:72`）。

---

## 7. 未证清单（诚实边界）

| # | 未证项 | 需要什么才能定 |
|---|---|---|
| 1 | GX9 的键包结构、以及 `0x041B5C12` 上"返回非 0 即跳过原生分发"是否成立 | 真机 + `probe_keypath.py`；或反汇编 `0x041B58A6`/`0x041B5C12` 的返回值契约 |
| 2 | GX9 有没有 `disp_mode==2` 那种"回放态"判定字 | 反汇编 `0x0403E042` 一带的 desc 字段，或找 `site B` 的触发条件 |
| 3 | 改 `sec+0xB70` 8 字节签名是否真能强制重传 | 一次开机实验（§5.3） |
| 4 | GX9 的"强制重绘"入口（S5 的 `commit_ui` 等价物） | 未定位 |
| 5 | OSD 平面能否安全写、双缓冲语义、谁在扫 | `private/osdplane/` 的 W1/W2 分级测试（`NOTES.md:321-331`），**本卡不写一个像素** |
| 6 | Luminol 的一切结论都来自源码 | **没有在 GX9/S5 真机上跑过任何一条**；S5 侧是"上游实现"级证据，不是我们复现过 |

---

## 8. 复跑（全是只读命令）

```bash
# LUT 数据路径 + 3 个调用点
sed -n '1,60p;  170,335p' out/luminol/src/sdk/include/common/s5_lv_lut.h
sed -n '476,600p; 4270,4380p; 5594,5630p' out/luminol/src/plugins/lut17.c

# UI 叠加：入口 / 门禁 / 状态保存恢复 / 开关
sed -n '991,1030p; 1918,2113p' out/luminol/src/sdk/src/s5_ui_render.c
sed -n '2620,2710p; 2725,2760p; 2845,2875p' out/luminol/src/sdk/src/s5_ui_mgr.c

# 键：闸门 / 去重 / 开窗 / 快门放行
sed -n '25,40p' out/luminol/src/sdk/include/s5_key_abi.h
sed -n '630,850p' out/luminol/src/sdk/src/s5_key.c

# 钩子引擎：写/还原/自愈/关机版
sed -n '170,205p; 330,430p; 630,740p' out/luminol/src/sdk/src/s5_hook.c

# 安全边界（铁律表 + 卡 I/O + EGL 生命周期）
sed -n '44,66p; 70,110p' out/luminol/src/docs/guides/core-engineering.md
sed -n '1,14p; 140,155p' out/luminol/src/loader/s5_devkit_loader.c

# 全仓"是否碰平面描述符"的反证
grep -rn "plane\|PLANE" out/luminol/src --include=*.c --include=*.h | grep -iv "y plane\|c plane\|plane_va\|PLANE_BYTES\|data plane"
```

GX9 侧引用（只读）：`docs/LUT-PIPELINE.md`、`private/eglhook/NOTES.md`、`private/osdplane/NOTES.md`、`private/keys-dead/NOTES.md`、`private/style-source/NOTES.md`。

---

## 9. 给 lead 的四句话

1. **改数据，不改固件**：LUT = 1 个槽指针 + 2 个 dirty 标志 + 1 次原厂 `apply` 调用；代码侧只补 3 个 4 字节 BL 调用点，运行期 NAND 零改动（`s5_lv_lut.h:33-46,155-201`、`lut17.c:5618-5626`、`loader:1-13`）。
2. **UI 画在相机自己的 draw surface 上，在 swap 里画、画完还状态**：没有自有表面、没有冻结交换、退出只是"不画 + 强制一帧"（`s5_ui_render.c:1923-2104`、`s5_ui_mgr.c:1003-1022`）。**GX9 上 eglSwapBuffers 每帧不走，所以这条路在 GX9 不可用**；等价位置是漏斗 `0x0480A442`，更优位置是独立 OSD 平面 `0x05EE5DE4+idx*0x400`。
3. **独占期 = 一个闸门 + 四重去重 + 200 ms 开窗 + 快门放行，退出是无状态交还**（`s5_ui_mgr.c:2328,2547-2559,2633-2702,2661-2667`）。
4. **最该抄的三条**：① LUT 只改 8 字节签名让门闸重传 + 强度靠重烘 729 节点（GX9：`image+0x14E4+0xB70`、`+0x00C`）；② 键的四件套纯逻辑（与地址无关，先上）；③ 不自己开缓冲/不冻 swap——要么寄生漏斗，要么用 OSD 平面（并撤正 `osdplane/NOTES.md:411` 的"这就是 Luminol 那条路"）。
