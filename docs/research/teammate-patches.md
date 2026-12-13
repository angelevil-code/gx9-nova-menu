# FuchaZ 补丁序列（0001–0028）精读：他怎么让 LUT 生效、又不把相机弄坏

> 交付：`private/peer-patches/`（私密，不进公开面）
> 日期：2026-12-13 晚
> 来源：`FuchaZ/gx9-nova-lab` `patches/gx9-nova-menu/0001..0028`（+ `PROGRESS.md`、`docs/`、issue #2）
> 我们这边：`port/gx9/navv50/`（本机现行载荷源码，行号以本机为准）
> **真机未跑**（我们没上机）。文中"他真机通过"都是**引用他的报告**（C 级），不是我们复跑；
> 凡是推测都写「未证」，不写成事实。
>
> 证据等级：**A** = 补丁/源码原文可逐行复核；**B** = 由代码结构推得；**C** = 他的真机报告原文；
> **未证** = 我们的推测，需要上机或实验才能定。

---

## 0. TL;DR（先看这五条）

1. **他的 apply 钩子只有 1 个站点**：打 `0x0403E990`（LUT apply 函数入口）第一条指令，`b.w` 到
   `0x04758010` 的 12 B relay，再进 `nav_lut_apply_tramp.S`；**重放原 prologue 后原地继续**，
   不改 apply 的返回值。**一个入口同时覆盖两个 caller**（dispatcher `0x0403F31E` 和固定图像
   `0x0403F7B6`），用 LR 区分（`0x0403F322` vs `0x0403E07A`）。
   ——我们 navv50 是打**两个 caller 站点**（`0x0403F31E` + `0x0403F7B6`），恢复面 ×2。
2. **他把"钩子"和"表"解耦**：LUT 表暂时读不到也**照装 apply 钩子**（`0026`），
   `apprep=` 只记录 prepare 结果；下次 apply 或菜单选表再补表。旧代码 `if (pr) return pr;`
   会让一次开机时的读卡失败变成**整趟没有 LUT 引擎**（真机日志 `apst=-5 apcalls=0 apwrite=0`）。
3. **读表只在 entry / 菜单任务，绝不在显示回调**；单缓冲 2187 B 按记录号缓存，
   失败 3 次 × 2 ms busy-wait，整包再重试一次，`want>0` 时最多 3 次调用保持 pending。
   规则不是口头约定：`check_navv4.py` 钉死 `"st.ready" not in gate_src`（READY 不许在
   `hook_swap` 里写，真机上那么干重启过相机）。
4. **Fn2 退出不弹 Q.MENU 的做法**（`0028`）：退出时**不** `keyfilter_release()`，而是把
   mask **缩窄到只剩 Fn2**（`keyfilter_set_mask(KF_K_FN2)`），保持到**键完全松开 +150 ms**
   （2 s 上限）由**驻留键钩**释放；`keyfilter.c` 的 group D 只清 Fn2（0x80），电源/快门位不动。
   原因：`nav_release_all()` 跑在显示钩子里，键任务稍后才构建 record / 处理 Q.MENU；
   立即恢复站点，相机会看到同一次 Fn2。
5. **他有两层残留恢复**：
   - `leftover_recover()`（`0015`，entry 里、gates 之前）：按"**先形状测试、只恢复自己的精确字**"
     恢复 5 类站点（FUNNEL / keyswallow / keyfilter / OSD / LUT lookup），`left=` 记位图；
   - `hook_swap` **首句**的"**tick 倒退 = 后来的开机**"守卫（`0017`）：旧钩子在新 entry 之前
     就跑到时，只 `leftover_recover()+unhook()`，**不重放、不写卡、不 compose**，放行本次交换。
   - `osd_vis_filter` 自己直读 tick 字 `0x05ED1BF4`，倒退就永久 disarm（`0017`）。
   ——我们 navv50 只有 **entry 层的 `nova_boot_guard()`**，没有"旧钩子抢跑"这一层。

---

## 1. 来源、完整性与可复现

### 1.1 拿到了什么

| 项 | 值 |
|---|---|
| 仓库 | `FuchaZ/gx9-nova-lab`（**只读**；token 来自 `~/.git-credentials-gx9-nova-menu`） |
| 路径 | `patches/gx9-nova-menu/0001..0028` |
| 文件 | 28 个补丁，**2,601,078 B**；逐个 sha256 见 `patches/SHA256SUMS.txt` |
| 额外参考 | `PROGRESS.md`（235,374 B）、`docs/analysis/*`、`docs/rescue/*`、`docs/status/*`、`patches/README.md`、issue #2 全文 |
| 拉取方式 | GitHub contents API + `raw.githubusercontent.com`（raw 有 35 断流，API 稳定） |

### 1.2 序列不自足（重要，影响"行号"的口径）

- 他的 `patches/README.md` 写明基线 **`18e93af`**（`angelevil-code/gx9-nova-menu`，2026-12-09），
  并说"`0011` 起为普通 diff（`git apply`），本目录**不保存完整源码树**；重建仍用兄弟工作树"。
- 我本机实测：在 `18e93af` 上 **`0001–0007` 能逐个干净应用**；`0008` 起失败
  （`check_navv4.py:664` 不匹配 + `nav_lut.h` 不存在）。
- 结论：**`0007` 与 `0008` 之间有一批没导出的 LUT 提交**（`nav_lut.c/.h`、`nav_lut_img.c`、
  `nav_lut_tramp.S` 等先存在），所以**无法用这 28 个补丁重建完整树**。
- 因此本文所有"他的行号"有两种口径，且都标出来：
  - **补丁行号**：`0013:533` = 补丁文件第 533 行；
  - **目标文件行号**：取 hunk 头的 `@@ -a,b +c,d @@` 里的 `+c`（= 生成补丁那一刻目标文件的行号）。
  - 例：`0028` 的 `@@ -1163,7 +1175,18 @@` → 函数 `nav_release_all` 目标文件约 **1175 行**。
- 函数名、地址、常量都是**补丁原文/A 级**，不受此影响。

### 1.3 他真机跑通了什么（引用，C 级）

- `0023`（`d200fac7…`，241,124 B）：用户 2026-12-13 确认"分组 / SET 即时改值 / AF/AE 回退 /
  dirty LED / 中文提示"正常（`PROGRESS.md` §34 补记 2）。
- `0027`（`545e603f…`，S5L 17³ + 4 槽）：用户确认"一切生效"（§37）。
- `0028`：**Fn2 退出 ✅ 不再弹 Q.MENU**；**首次插卡冷启动仍 ❌**（O16，未闭环）（§37）。
- `0023` 之后仍开着的：O16 冷启动、O17 `NOVAUI.CFG` store 读写失败、O4 唤回后 OSDOFF 不重装。

---

## 2. 五问五答（他要做的五件事，逐条落到函数/地址/行号）

### a) LUT apply 钩子怎么装、几个站点、返回值怎么处理

**站点：1 个（apply 函数入口），不是 2 个 caller。**

`nav_lut_img.c` 头部注释（`0013:533–550`，整文件重写段）把话写死了：

```
APPLY_SITE       0x0403E990   /* 0x04 alias of 0x8403E990 */
APPLY_SITE_ORIG  0xB088B510   /* 10 b5 88 b0 = push {r4,lr}; sub sp,#0x20 */
APPLY_RELAY_SITE 0x04758010   /* second relay in the FF tail, 16-byte aligned */
APPLY_RESUME     0x8403E996   /* after the replayed prologue */
```

理由（同段注释）：`0x8403E990` 的扇入只有 2 个 —— `0x8403F31E bl`（dispatcher）和
`0x8403F7B6 b.w`（alternate fixed image，尾调用，没有自己的返回地址）。**"hook the callee
is cleaner than patching the two call sites"**。

**装配链**（A）：

```
B.W 覆盖 0x0403E990 首 4 B
  -> 0x04758010  (12 B relay)
       +0x00 df f8 04 c0   ldr.w r12, [pc, #4]
       +0x04 60 47         bx    r12
       +0x06 00 bf         nop
       +0x08 <tramp>       .word nav_lut_apply_hook | 1
  -> nav_lut_apply_tramp.S：重放原 prologue，调 nav_lut_apply_probe(sec, lr)，回 0x8403E996
```

- 契约写在 `0013:1044–1056`（`nav_lut_apply_probe` 上方的注释）：
  "the stub replays the prologue and calls this function with **r0 = section pointer** and
  **r1 = the caller's LR**. The LR tells which path called us … compare `lr & ~1`"。
- **返回值**：`nav_lut_apply_probe()` 是 **void**，钩子**不碰 apply 的返回值**；apply 函数体照常
  跑完，`pop {r4,pc}` 回到原 caller（`0x0403F322` 或 `0x0403E07A`）。这一点和我们 navv50
  的"relay 里 tail-call 固件 apply"是**语义等价**的两条路。
- **每次 apply 都写，不跳过**（`0013:1288–1320` `nav_lut_apply_write()`）：作者真机规则 ——
  `0x0403E990` 每次把 `sec[4]` bit0 变成硬件 CFG（`0x040466C4`），"already written" 的跳过会让
  表在、开关没开，JPEG 仍是原图。写的内容：729 节点 + `flags`（默认 0x07，可 0x05）+
  `value=0` + `mode=7` + 8 B 签名；**不写 `sec+0x000`（unit 是固件写的）**；最后
  `dcache_clean(sec, 0xC20)`。
- **固定图像分流**（`0011:215–230` 首次加入；`0013` 整文件重写后见抽取文件
  `.raw/analysis/nav_lut_img_0013.c:455` 的 `nav_lut_apply_probe()`）：`lr & ~1 == 0x0403E07A` 时把该 image 的
  section 恢复原厂（`flags=0 / value=0 / mode=0` + `dcache_clean(sec,0xC20)`），计数 `apfix=`。
  这就是他 2026-12-11 的真机修复（回放里未被套 LUT 的照片不再被染色）。
- **安装 / 收养 / 重指 / 释放**（`nav_lut_img.c`）：
  | 函数 | 位置 | 行为 |
  |---|---|---|
  | `nav_lut_apply_install(write)` | `0026 @@ +842`（`nav_lut_img.c:842` 区） | 先 prepare（仅当 `write`），**失败也继续装**（`g_apply_prep_err` 记录，`apprep=`）；`bw_encode` 失败 -2；站点已是**自己的 B.W** 就收养（`0014 @@ +793`：`if (cur == word) { apply_relay_write(...); g_apply_armed=1; return 0; }`）；原字才写；`poke_code` 写+读回 |
  | `nav_lut_apply_retarget()` | `0025 @@ +862`（`nav_lut_img.c:862` 区） | entry 第一行调用：若站点是本版的 B.W，只重指 relay 字面量，**不解除武装**（换构建后旧字面量会跳进新镜像中间） |
  | `nav_lut_apply_release()` | `0013` 抽取文件 `nav_lut_img.c:725` 区 | 只在 `g_apply_armed`（本版装过）时写回原字；**不靠 "site != original" 判断**（LUTAPPLY=0 的 harness 里站点可能没映射，写回会造出站点外 diff） |
  | `poke_code()` | `0013` 抽取文件 | IRQ-lock → `p_poke32` → `gx9_icache_sync_smp` → 读回；2 次尝试 |
- **另两个 LUT 相关站点（不是 apply）**：
  - `IP_SITE 0x041BAFC0`（`0x841BAFC0` 的别名，`bl 0x841BA9EC` 图像 builder）→ `nav_lut_push_hook`
    → 真 builder 返回后 `nav_lut_after_build(struct)` 用 `IP_LOOKUP 0x8405056C` 取 kind=1 image，
    直接 `nav_lut_apply(image)`；这是"不依赖 apply 被调用"的写入路径（抽取文件
    `.raw/analysis/nav_lut_img_0013.c:287–302`；补丁 `0013:1169`）。
  - `LUT_LOOKUP_SITE 0x0405056C` → `nav_lut_lookup_hook`，**只计数**（`nav_lut_lookup_note`），
    不改行为；启动时 `nav_lut_lookup_recover()` 恢复它。
- **swap 兜底**：`nav_lut_push(idx)`（`0013` 抽取文件 314 行起）在 builder 不可靠时直接写 kind=1
  image，**只在 armed 时**，第一次 + 之后每 60 次交换刷新一次；不写卡。

**和我们 navv50 的差别（A）**：我们是 `LUT_SITE 0x0403F31E` + `LUT_SITE2 0x0403F7B6`
（`port/gx9/navv50/lut_hook.h:39/49`）两个 caller 站点 → 8 B trampoline `0x03E9F0EC`
（`lut_hook.h:56`）→ `lut3d_relay()`（`lut_relay.S`），relay 里按 LR 分流并 **tail-call**
固件 apply（`bx r3`，LR 保持）。**功能上我们已把 fixed-image 分流端口过来了**，但：
- 我们是 **2 个站点**，释放/守卫/恢复面比他的 1 个入口大；
- 我们的 trampoline 在 `0x03E9F0EC`，**和他在同一地址**（见 §7 共享槽位冲突）。

### b) LUT 表怎么读（上下文/缓存/失败重试）

**上下文：entry / 菜单任务，不在显示回调。** 他 issue #2 的原话：

1. `entry()`：装 apply 钩子时 `nav_lut_apply_install()` → `nav_lut_apply_prepare()` →
   `nav_lut_table()`，读一次 `a:\NOVALUTS.BIN` 的 2187 B 进静态缓冲；
2. 菜单任务：选表/强度 → `nav_lut_set()` / `nav_lut_set_strength()` → `nav_lut_select_hook()` →
   `nav_lut_apply_repack()` → `nav_lut_apply_prepare()` → `nav_lut_table()`；**缓存命中直接返回指针**，
   只有换到另一张表才 open/seek/read；
3. 图像侧（IP/builder/apply 回调）：`nav_lut_apply()` 只读已打包的 `g_apply_nodes`（2,916 B + 8 B
   签名），**不碰卡**；0018 起注释原话是 "the image path does no card I/O after the first read"；
4. 写卡只在释放路径 `nav_persist()`，不在显示钩子。

代码（`0018` 整文件重写 `nav_lut.c`，`@@ -1,306 +1,444 @@`，A）：

| 机制 | 函数 | 行（抽取文件）/补丁 | 细节 |
|---|---|---|---|
| 包头+名字 | `lut_load_pack()` | 135 起 | `NLUT` + u16 n + u16 rec；`rec` 必须在 `LUT_TAB_OFF+2187 .. 4096`；**只读 24 B 名字头**，跳过非 card group、空名；每行记 `lut_rec[]` 记录号 |
| 失败关闭 | `lut_load()` | 195 起 | 任何 seek/read 错都把 `lut_n=0`（不留半个目录）；cube 槽独立扫描，pack 坏了 cube 仍可用 |
| 整包重试 | `nav_lut_count()` | 226 起 | 一次失败后 `lut_retry_done` 允许**再整包读一次**，防"真没卡"被打爆 |
| 单表缓存 | `nav_lut_table(i)` | 285 起 | 一个 static `lut_tab[2187]`；按 **record 号**（不是列表下标）缓存；cube 用 `LUT_CUBE_MAGIC` + slot 标记；`nav_lut_reload()` 丢缓存 |
| 有界重试 | `lut_read_record()` + `nav_lut_table()` | 262/285 | **3 次**，每次失败后 **2 ms busy-wait**（`p_ticks()`，entry/menu 上下文，不在 swap） |
| pending 选择 | `nav_lut_sel()` | 340 起 | `want>0` 且包暂时读不到 → `lut_sel_done=0` 保持，**最多 3 次调用**；之后才落 0；`lut_want` 记住显式请求，重 clamp 不丢 |
| 不写坏 store | `nav_lut_set()` | 373 起 | 只有 `i == lut_want`（真的能落地）才 `nav_store_set`；读不到包时 clamp 成 0 **不落盘** |
| 失败码 | `lut_last_err` | 262 | `luterr=` 0 ok / 1 open / 2 header / 3 magic / 4 header 不一致 / 5 seek / 6 read / 7 cube parse / 8 S5L |
| 页面刷新 | `nav_lut_gen()` | 240 起 | 每次 `lut_load()` 自增；LUT 页值列表按 `(count, generation)` 重建（同数量换包也刷新） |
| 强度持久化 | `nav_lut_strength_save()` | 428 起 | 写 `a:\NOVAUI.LUT` 的 `LUTSTR=` 后**读回逐字节比对**（卡 fs 无 fsync，短写可能报成功） |

**多表/格式演进（0027，A→B）**：`a:\NOVALUTS.BIN` 是记录式容器（`rec=2212`：24 B 名字/组 +
2187 B 表；`NAV_LUT_MAX=32`），另有 4 个固定名 `.cube` 槽；`0027` 再加 **S5L1 17³**
（64 B 头 + 19,652 B Direct-YCbCr 表，取 729 个 9³ 子集点）+ **4 槽内存缓存**，
切 A→B→A 不再读卡；失败码 `luterr=8`。18 个 `NO VALUTS` 槽位 = 15 pack + 4 cube + Off
（页面值上限 20）。

**和我们 navv50 的差别（A）**：我们是单文件 `a:\NOVALUT.BIN`（32 B 头 + 729×4 节点），
`lut3d_init()` 在 entry 读，失败由 `lut3d_card_reload()` 有界重读；**没有名字/多记录/多表缓存**，
也没有 17³ S5L 槽。我们的"表"是打包好的 9³ 节点，省掉他的 float/`.cube` 解析，但换表/换 look
的卡读路径更粗。

### c) 菜单/UI：冻结还是实时？冻结多久？退出怎么恢复？

**冻结（frozen swap），不是实时。** 全屏菜单的交换路径（base navv4 + 他 0013/0023 未改）：

```c
/* hook_swap(u32 surface, u32 *idxp) */
*idxp = (u32)r.idx;                 /* 索引原样写回："交换发生了"，但画面不翻 */
((u32 (*)(void))(EGL_WAIT_CLIENT | 1u))();   /* 排空 GPU 队列 */
st.suppressed++;
return 1u;                          /* 吞掉固件自己的交换 */
```

- 他的 `PROGRESS §38` 原话："当前全屏菜单是**冻结交换**（`compose` + `return 1`），不是浮窗"。
- 画面画进 **`r.front`**（固件正在扫描的那块 buffer），不是 back；`compose(r.front, r.stride)`
  在 `hook_swap` 里调用（base navv4 的 `navv4/navanav.c` 同款）。
- **冻结多久**：预算 `DEF_FRAMES=300` 次被吞的交换 / `DEF_HOLD_MS=15000` ms，**哪个先到就释放**
  （base `navv4/navanav.c:161–163`；`0024` 另把 `DEF_SETTLE_MS` 3000→1000，`0024:114–120`）。
  到点自动 `nav_release_all()` + 本次交换真发生。
- **退出怎么恢复**（顺序即不变量）：
  1. `nav_release_all()`：`lut_release_all()`（含 keyswallow/keyfilter/UI hook）→
     `osd_off_disarm(1)`（**重放捕获到的 11 字可见性记录**，OSD 平面回来）→ `keyhook_release()`
     → 逐站点读回（`rbad=`）→ **`unhook()` 最后**（漏斗是"接管本身"）；
  2. `nav_persist()`（只在释放路径写卡）；
  3. `return 0u`：**让这一次交换真的发生**，相机拿回画面；
  4. `log_final()`。
- **冻结帧守卫**：`intact`（每 8 次交换抽样 8 个 band 的 hash；被外部写就只重画被污染的 band，
  `repair=1`）；`pix_guard`（compose 前要求 front 看起来像像素；`PG_FORCE_AFTER=8` 后可 latch
  强行放行）；`idxflip` 统计索引被挪的次数。`0023` 没改这些。
- **退出后还有 AWAY 模式**（`0007`）：`AWAY=1` 时 Fn2 不 `unhook()`，而是隐藏并保留钩子，
  之后可再唤起；`AWAY=0` 是原路径。他的产品卡是 `AWAY` 未写（默认 0），即**退出=真卸载**。

**和我们 navv50 的差别（A，且很关键）**：
- 我们也冻结（`away_pass_state()` 要求 `!st.away_menu`，`navanav.c:2869`，所以菜单开着时不是
  pass-through）；**但卡上 `FRAMES=6000`、`HOLD=1800000`（30 分钟）**
  （`port/gx9/navv50/cardconf/NOVAHOLD.CFG`），他的默认是 **300 帧 / 15 s**。
  退出路径一旦失败，我们会把"冻结画面"挂到 30 分钟，看起来就是相机死机；他 15 s 自动还。
- 我们卡上 `OSDOFF=0 / OSDMENU=1`（菜单级 OSD），他 `OSDOFF=1 / OSDMENU=0`（整趟关）。
  我们 issue #2 自己写过：**菜单级 OSD 在 GX9 上（我们的实现）不通，整趟关才有效**。
- 我们 `AWAY=1`：退出后常驻隐藏、pass-through；他默认退出真卸载。

### d) 键处理：Fn2 退出怎么做到不弹 Q.MENU

**站点/机制（A）**：`keyfilter` 打**`record_writer` 入口 `KF_SITE 0x041B4F6C`**
（`push.w {r4-r11,lr}` = `0x41F0E92D`），B.W 到 8 B thunk `0x03E9F0E4`
（`00 4b 18 47` + handler 字面量），进 `kf_entry`（`keyfilter.S`）→ `kf_filter(rec, mask)` →
重放被挤掉的 push → `0x041B4F70`。

- 它在 **mask 层**过滤（`rec+0x00 / +0x10 / +0x20 / +0x44` 四组共用一份 mask），
  不是改记录里的码字；默认 `KF_DEF_MASK = UP|DOWN|LEFT|RIGHT|MENU|FN2|AFAE`。
- **group D（命令键组，电源/快门共用）原本一律不碰**；`0028` 改成**只清 Fn2（0x80）**，
  电源/快门位一个不动（`0028:261–300`，`keyfilter.c` `@@ -109,7 +109,14 @@`）。

**Fn2 退出的"最后一口气"（`0028`，A）**：`nav_release_all()` 里

```c
if (!cfg.lutkeep) nav_lut_img_release();
...
keyswallow_release();
-   keyfilter_release();
+   if (cfg.keyfilter && cfg.persist && st.keyhook == 0u && keyfilter_installed()) {
+       keyfilter_set_mask(KF_K_FN2);   /* 只留 Fn2，站点继续装着 */
+       st.kf_grace = 1u; st.kf_t = p_ticks(); st.kf_zero_t = 0u;
+   } else {
+       keyfilter_release();
+   }
```

`nav_keyhook_event()`（驻留键钩）里：

```c
if (st.kf_grace) {
    if (kw == 0u) {                      /* 键完全松开 */
        if (!st.kf_zero_t) st.kf_zero_t = now;
        if ((now - st.kf_zero_t) >= 150u || (now - st.kf_t) >= 2000u) {
            keyfilter_release(); st.kf_grace = 0u;
        }
    } else { ... 2 s 上限 ... }
}
```

**为什么必须这样**：`nav_release_all()` 跑在**显示钩子**里，而键任务稍后才构建 key record、
相机的 Q.MENU 处理也在后面；如果这时就把 `record_writer` 恢复，**同一个 Fn2 会被相机看到** →
弹 Q.MENU。真机判据：`kfg=` 字段，用户确认 `0028` 后不再弹（C 级）。
`rbad` 审计在 grace 期间**故意跳过 KF_SITE**（否则会误报 `rbad=1`）。

**我们 navv50 的做法（A，正好相反）**：`mute_key2` 打 **`0x041B5C2C`**（键任务里
`bl 0x041B5150` 的 record builder 调用点，`mute_key2.h:58`），在**已构建的记录 `0x062191F8`**
上清位（不是 mask 层）；而 `nova_release_run()`（`navanav.c:2787`）里 **`mute_release()` 在
`navanav.c:2800` 立即执行**。也就是说：**我们是在 Fn2 还按着的时候就把过滤撤了** —— 这正是
他 `0028` 修掉的那个泄漏。此外卡上 `MUTEKEY=0`，等于**根本没装过滤器**（见 §6）。

### e) 显示：画进哪个缓冲？OSD/MUTE 站点？守卫/残留恢复？

- **缓冲**：`r.front`（当前扫描输出），`*idxp` 不变，`return 1` 吞交换。**不画 back**，
  也没有"先画 back 再 swap"的浮窗路径（§38 把它列为下一阶段 P0）。
- **OSD**：不挂钩"绘制"函数，而是挂**可见性 applier 入口 `0x0407F9AA`**
  （`push {r4,lr}; sub sp,#0x138; mov r4,r0` = `0xB0CEB510`）→ B.W 到 loader 槽里的
  **28 B trampoline `0x03E9F0C8`**（`osd_off.c` 头，base navv4 同款）。
  filter 做两件事：`v[8] = 0`（**只对 LCD output**）+ 保存固件的 11 字可见性记录；
  `osd_off_disarm(1)` 时**重放**这份记录，把 OSD 平面真正打开再恢复 applier 原字。
  他的产品配置是 **`OSDOFF=1`（整趟关）**，不是菜单级。
- **MUTE**：两条路 —— `keyswallow`（`0x041B4EE4` 发布口整体 return 1，`SWALLOW=1/3`，
  会连快门半按/电源一起闷掉）和 `keyfilter`（`0x041B4F6C` mask 层，选择性）。
  他最终卡 `SWALLOW=0`、`KEYFILTER=1` —— **用选择性过滤，不用整体静音**。
- **守卫/残留恢复**：
  - `pix_guard`：compose 前判 front 是否像像素（alpha/均匀性），`PG_FORCE_AFTER` 后 latch；
  - `intact`/`repair`：冻结帧被外部写 → 只重画被污染的 band；
  - `rbad`：释放后逐站点读回（4 B）数"还有几个站点不是原字"，写进日志；
  - `leftover_recover()` + tick 倒退守卫（见 §4.1）；
  - `osd_vis_filter` 自己识别后一次开机并永久 disarm（tick 字 `0x05ED1BF4`）；
  - **不刷 flash/EEPROM**：所有站点都是 RAM 里的程序页，断电即恢复。

---

## 3. 与我们 navv50 的逐条对比表

> 行号：他 = 补丁 hunk 目标行（括号注补丁号）；我们 = 本机 `port/gx9/navv50/` 现行源码行号。
> "差异可能导致什么"里没上机验证的一律标 **未证**。

| 主题 | 他们（FuchaZ 0023/0028 线） | 我们（navv50） | 差异可能导致什么 |
|---|---|---|---|
| **LUT apply 钩子站点** | **apply 函数入口 1 个**：`0x0403E990` 首 4 B（原字 `0xB088B510`）→ `b.w 0x04758010`（12 B relay）→ `nav_lut_apply_tramp.S`（补丁 0013:533–550；目标 `nav_lut_img.c` 头注释） | **两个 caller 站点**：`LUT_SITE 0x0403F31E`（`bl`）+ `LUT_SITE2 0x0403F7B6`（`b.w`）→ 8 B trampoline `0x03E9F0EC` → `lut3d_relay()`（`lut_hook.h:39/49/56`；`lut_hook.c:591` 安装） | 他的恢复面 1 个；我们 2 个。任何一次只恢复一个、或对 `LUT_SITE2` 的邻居/后字检查失败（`lut_hook.c:608` 要求 `pop.w` 邻居 + `ldr r4` 后字），都可能让固定图像/回放路径留补丁；他靠"钩 callee + LR 分流"从结构上没有这个二选一 |
| **钩子返回值** | `nav_lut_apply_probe(sec,lr)` 是 **void**；tramp **重放 prologue** 后回 `0x8403E996`，apply 正常跑完，返回值原样（0013:1044–1056） | `lut_relay.S` 写完表后 **tail-call** 固件 apply（`bx r3`，LR 不动），apply 返回值原样回 caller | 语义等价。差别在"多一层调用/多一个 relay 区"：我们在 `0x03E9F0EC`，他在 `0x04758010` + 同址 trampoline（见 §7 冲突） |
| **钩子与表解耦** | `nav_lut_apply_install()` **prepare 失败也装钩**（0026 `@@ +842`）；`apprep=` 记录；`nav_lut_apply_retry()` entry 延迟补表（0026 `@@ +878`） | `lut3d_hook_install()`（`lut_hook.c:591`）要求 `lut3d_ready()`/表有效才装；卡读失败→本趟无 LUT（`g_why=LUT_WHY_*`） | 一次开机读卡失败 → 我们整趟没有 LUT 钩子（他 0026 的真机日志正是 `apst=-5 apcalls=0 apwrite=0`，9 次切换只改内存）。**这条是我们最可能在真机上"LUT 不生效"的机制** |
| **带表/多表** | `NOVALUTS.BIN` 记录式（24 B 名字 + 2187 B 表，`rec=2212`，15 条）+ 4 个 `.cube` 槽 + 0027 的 4 个 S5L 17³ 槽 + 4 槽缓存（`0018` 抽取文件 `nav_lut.c:135–338`；0027 见文档） | `a:\NOVALUT.BIN` 单文件（32 B 头 + 729×4 节点），`lut3d_init()`/`lut3d_card_reload()`；无名字/多记录/多槽缓存 | 换 look/换表我们要重读/重启；他的菜单里有真实标题、Off/多表，切换只读 ~20 KB 或纯内存。**我们"选了但没生效"的概率更高** |
| **读表上下文** | entry / 菜单任务；**任何 SD I/O 不进显示回调**；门禁钉死 `"st.ready" not in gate_src`（`0015:172`；issue #2 回答） | `lut3d_init()` 在 entry；但 film/强度页有一部分 SET 仍在显示回调读卡（我们 issue #2 自述：`filmpend=0`，按确认黑屏+震动） | **我们的黑屏+震动**：显示钩子里同步读卡撞上显示路径。他的规则是"请求闩锁 + 任务里读 + pending"，我们 film 页没接上 |
| **菜单冻结** | 冻结 `r.front` + `*idxp` 同值 + `return 1`；预算 **300 帧 / 15 s**（base `navv4/navanav.c:161–163`；0013 未改） | 也冻结（`away_pass_state()` 要求 `!st.away_menu`，`navanav.c:2869`），但卡上 **`FRAMES=6000` / `HOLD=1800000`（30 min）**、`SETTLE=1000`（`cardconf/NOVAHOLD.CFG`） | 我们的"冻结"可能挂 30 分钟：退出路径失败/键被吞时，用户看到的是**相机死机**；他 15 s 自动还。也放大"菜单开着关机"的残留窗口（他的白屏根因） |
| **退出恢复** | `nav_release_all()`：LUT（按 `LUTKEEP`）→ keyswallow/keyfilter → `osd_off_disarm(1)` 重放 → `keyhook_release()` → **逐站点读回 `rbad=`** → `unhook()` 最后 → `return 0`（0028 `@@ +1175`；0013 `@@ +1081` 区） | `nova_release_run()`（`navanav.c:2787`）：`mute_release()`（:2800）→ `osd_off_disarm(1)`（:2810）→ `lut3d_hook_release()`（:2816）→ … → `restore_site(st.patched)`（funnel，:2773 在 finish）→ `rep_score()`（:2701）读回 `rbad` | 我们也"先固件后漏斗 + 读回"，结构同源；差别是**mute 释放时机**（见下一行）与**OSD 作用域** |
| **键处理（Fn2/Q.MENU）** | `keyfilter` 在 `record_writer` 入口 **`0x041B4F6C`**、**mask 层**过滤；退出时 `keyfilter_set_mask(KF_K_FN2)` + `kf_grace`，键松开 +150 ms（2 s 上限）由**驻留键钩**释放；group D 只清 Fn2（0028:98–150/261–300；keyfilter.h 0012:3796–3912） | `mute_key2` 在 **`0x041B5C2C`**（record builder 调用点）清**已构建记录** `0x062191F8` 的位；`nova_release_run()` 里 **`mute_release()` 立即恢复**（`navanav.c:2800`）；卡上 **`MUTEKEY=0`**（等于没过滤） | **这直接解释 Fn2 弹 Q.MENU**：我们在 Fn2 还按着时撤掉过滤，相机看到同一个 Fn2。`MUTEKEY=0` 还解释"方向键异常"（菜单键全漏给相机 UI）。未证但机制闭合 |
| **相机设置行** | `nav_camset.c` 3 行全部 `verified=0`，`nav_cs_write()` **拒绝所有写**（0003 全文）；O7 明确"navv4 **不含**写入相机的路径" | **代码有能力**：`whitelist.c` 13 行（page0 六 + page9 七）经 L2 派发器 `0x04270042` 写，`p0_commit()` 是唯一出口（`navanav.c:2241–2247`），`page0_live.c:617`/`page9_live.c:475` 读写 `0x03EAF000`。**但当前卡把这条路关了**：`REAL=0` / `P9REAL=0` → `p0_commit()` 等入口直接返回（`page0_live.h:26`）；页 2/3 是 preview-only（`p23_page.h:1–18`，无写代码）。`SUBMIT_GUARD=0` | 他"没有这个面"，我们"有这个面但当前卡默认关着"。**"模式被改成摄像/无声/网格"不能归到相机行写入上（当前卡 REAL=0）**；更可能是键漏给相机 UI + 菜单级 OSD。`REAL=1`/`P9REAL=1` 的卡形是**潜在**风险（未证），别随手开 |
| **残留恢复（entry）** | `leftover_recover()`（0015 `@@ +2328`）：5 类站点，**形状测试→只恢复自己的精确字→读回**，`left=` 位图；entry 在 gates **之前**调用（0015:1160 区） | `nova_boot_guard()`（`navanav.c:1487`）：7 站点两阶段（phase1 只分类不写；`ours`→恢复+读回；`foreign`→**REFUSE 整趟**，`navanav.c:5685`）；入口顺序 5636 fuse → 5658 guard → 5663 cfg_load | 我们守卫更"硬"（foreign 就拒绝），他更"保守"（不认识就不动、只恢复自己的）。两者都能防"写坏别人"，但**他额外有一层钩子内守卫**（见下一行），我们没有 |
| **残留恢复（钩子内）** | `hook_swap` **首句**：`st.t0 && (int)(p_ticks()-st.t0) < 0` → 后来的开机 → `leftover_recover()+unhook()`，**不重放/不写卡/不 compose**，`return 0`（0017 `@@ +1344`）；`osd_vis_filter` 自读 tick `0x05ED1BF4` 倒退即永久 disarm（0017:204–283） | 无。`nova_boot_guard()` 只在 entry 跑；旧钩子若在 entry 之前动作，我们看不到（我们自己的 O1 报告也承认"守卫触发与修复未建立因果"） | **菜单开着关机**：旧 OSD 钩子在新一趟 entry 之前就会改固件记录 → 白屏（他 O3 的根因/修复）。我们只有 entry 层，可能已经晚一步。**这条最值得抄** |
| **门禁/日志** | `rbad=`（释放读回）、`stale=`/`prevopen=`（RAM magic `0x4E564E56` + `verdict/done`+`osd_off_stale`）、`apprep=`、`luterr=`、`kfg=`、`pkh_*`/`when=`；`check_navv4.py` 钉死代码形状 | `rbad=`（`navanav.c:5024–5028`）、`guard=`/`stale=`/`gwhy=`/`gsite=`/`gsitew=`、`rel=`、`fuse=`；`check50.sh` 等 | 双方都有读回；他多了"上一趟现场"的 RAM 指纹（`prevopen`）和钩子级 `stale`，这正是定位白屏的关键字段 |

---

## 4. 四个明确回答

### 4.1 他们有没有做"站点残留恢复"（类似我们的 `nova_boot_guard`）？判据是什么？

**有，而且是两层；判据是"形状测试 + 精确字"，不是"猜"。**

| 层 | 函数/位置 | 判据 | 动作 |
|---|---|---|---|
| entry 层 | `leftover_recover()`（0015 `@@ +2328`；entry 在 gates 之前，0015:1160 区） | 每个站点**先按本版会写的字重新编码**（如 `enc_bw(FUNNEL, STUB_SLOT)`），与当前字**逐位比较**；模块自己的站点由 `keyswallow_recover()/keyfilter_recover()/osd_off_recover()/nav_lut_lookup_recover()` 用各自发布的常量判 | 只恢复"自己的精确字"，否则**不动**；FUNNEL 恢复后**再读回**确认；`left=` 记 restored 位图（`LEFT_FUNNEL 1 / LEFT_KEYSW 2 / LEFT_KFILT 4 / LEFT_OSD 8 / LEFT_LUTLK 0x10`） |
| 钩子层 | `hook_swap` 首句 tick 倒退（0017 `@@ +1344`） | `st.t0` 非零且 `(int)(p_ticks() - st.t0) < 0`：tick 每次开机从 0 重新开始，上一趟的 `t0` 是大数 | `st.stale++` → `leftover_recover()` → `unhook()` → `return 0`；**不重放、不写卡、不 compose、不 log**（"give the camera back and do NOTHING else"） |
| OSD 自愈 | `osd_vis_filter`（0017:204–283） | 直读 tick 字 `0x05ED1BF4`（IRQ off + lock 0x13 持有，不调 `sys_ticks`），与上次 `g.tick` 比较，倒退 | `g.armed=0; g.installed=0; g.stale=1`，之后逐条放行，等 `leftover_recover()` 恢复 applier 原字 |
| 现场指纹 | `entry()` pre-`init_mem` | `st.magic == 0x4E564E56`（"NVNV"）时才读：`prev_stale` = `st.stale` 或 `osd_off_stale()?2:0`；`prev_open` = magic 且 (`prev_stale` 或 (`verdict==V_HOOKED` 且 `!done`)) | 只进日志（`stale=` / `prevopen=`），**不做决策** |

**和我们的差异**：我们的 `nova_boot_guard()`（`navanav.c:1487`）在 **entry、cfg_load 之前**扫
**7 个站点**（FUNNEL / OSD_APPLIER / MUTE_SITE / MUTE2_SITE / LUT_SITE / LUT_SITE2 / UI_RECV），
phase 1 **只分类不写**；`ours` → 恢复 + 读回；`foreign` → **`GUARD_REFUSE` 整趟拒绝**
（`navanav.c:5685`）。我们**没有**"旧钩子抢在 entry 之前动作"的钩子内守卫，也没有
`prevopen` 这种"上一趟是否还开着"的 RAM 指纹。

### 4.2 他们怎么保证"不改坏相机"？有没有一条通用规则？

有，而且能写成一句话：**"只写/只恢复自己精确认识的字；不认识就不动；所有写都读回；所有卡 I/O
都不在显示回调。"** 拆成七条（都能在代码里找到落点）：

1. **安装前形状门 + 写后读回**：站点字、邻居、callee、relay/thunk 槽（必须 0xFF 或自己的形状）
   全部核对；一个不匹配 → **一字节都不写**（`keyfilter.h`/`mute_key2.h`/`lut_hook.h` 的 install
   契约；`poke_code()` 2 次重试 + 读回）。
2. **只恢复自己的字**：`nav_lut_apply_release()` 用 `g_apply_armed` 而不是"站点≠原字"；
   `leftover_recover()` 先编码本版会写的字再比较；"不认识就拒绝而不是清"（issue #2 原话）。
3. **不覆盖别人的字节**：`slot_is_our_stub()`/`thunk_is_ff()` 只认自己的形状；foreign → `why=slot`
   拒绝；`rbad` 审计只审计**本趟装过**的站点（0016 修过一次误报）。
4. **卡 I/O 绝不进显示回调**：`hook_swap` 只做记录读取/latch 消费/compose/present；
   `check_navv4.py` 钉死 `"st.ready" not in gate_src`（"READY is never written from hook_swap
   (hardware: that restarted the camera)"）；写卡只在 `nav_persist()`（释放路径）。
5. **不写相机设置行**：`nav_camset.c` 全部 `verified=0`，`nav_cs_write()` 一律拒绝；
   O7 明确"navv4 不含写入相机的路径"。——他的菜单只改 NOVA 自己的设置（语言/菜单样式/强调色/
   LUT 选择/强度），**不动相机的模式/画质/快门**。
6. **命令键组只清 Fn2**：group D（电源/快门共用）永不 blanket 过滤；`0028` 才允许清 `0x80`，
   电源/快门位一个不动。
7. **不刷 flash/EEPROM、可回滚**：所有站点是 RAM 里的程序页，断电即恢复；`payload_verify()` 在
   `init_mem()` 之前，坏包直接 `return 0`（不写日志/不写卡/不碰站点）；回滚靠卡上换回旧 BIN。

### 4.3 他们的菜单是冻结还是实时？如果冻结，退出后怎么保证画面正常？

- **冻结**：`compose(r.front, r.stride)` + `*idxp` 原值 + `eglWaitClient()` + `return 1`
  （吞掉固件交换）。不是实时叠加，也不是浮窗（§38 把"不冻结浮窗"列为下一阶段）。
- **冻结上限 300 帧 / 15 s**，到点自动释放（`DEF_FRAMES/DEF_HOLD_MS`）。
- **退出后画面正常的四件事**：
  1. 释放路径 `return 0` → **这一次交换真的发生**，相机重新拥有扫描输出；
  2. `osd_off_disarm(1)` → 重放 11 字可见性记录 → **OSD 平面恢复**（不是只把 applier 原字写回）；
  3. 逐站点读回（`rbad=0`）→ 日志证明"真的还回去了"，不是"我以为"；
  4. 若相机在菜单开着时关机：下次开机由 **tick 倒退守卫**在第一次交换就还回去
     （`leftover_recover + unhook`，不重放/不写卡），并用 `stale=` / `prevopen=` 留证。
- **冻结帧自身的守卫**：`pix_guard`（front 不像像素就重试/latch）、`intact`（被外部写 → 只重画
  被污染的 band）、`idxflip`（索引被挪计数）。

### 4.4 他们有没有踩过"模式被改/无声/网格"这类坑？

**在他 `PROGRESS.md` 里没有找到"模式被改成摄像 / 快门声消失 / 回放网格"的直接记录。**
最接近的是这五类，且都不是"写相机设置行"造成的：

| 他踩过的坑 | 记录 | 根因/修法 |
|---|---|---|
| **串键/方向键异常**（O2） | PROGRESS §32、OPEN-ISSUES O2 | 默认 `MUTE_MASK` 与组 B 拨盘 nibble 冲突（`0x8` 既是 `K_UP` 又是转盘 2 的负方向）；`0015` 改成组 B 不再清拨盘 nibble。**真机未复核**（他自己写的） |
| **菜单键漏给相机**（SWALLOW=0 的代价） | PROGRESS §23 | "菜单操作同时被相机接收（方向键/MENU 触发相机界面）"；后续用 `KEYFILTER=1` 选择性过滤 |
| **Fn2 弹 Q.MENU**（O15） | OPEN-ISSUES O15、§37 | `nav_release_all()` 里立即 `keyfilter_release()`；`0028` 改成缩窄 mask + 键松开后 150 ms 释放 |
| **菜单开着关机 → 下次白屏**（O3） | PROGRESS §29/§30、OPEN-ISSUES O3 | 旧 OSD 钩子在新 entry 之前动作；`0017` tick 倒退守卫，真机 8 趟不白屏，flight 18 捕到 `stale=1 prevopen=1` |
| **回放照片被套 LUT** | PROGRESS §22 | `0x0403E07A` 固定图像路径；apply 钩子按 LR 分流并恢复原厂 section（`apfix=92`） |
| **菜单里按确认黑屏+震动**（他们参考实现/我们这边） | 我们 issue #2 | 显示回调里同步读卡；他的规则是"任务里读 + 请求闩锁 + pending" |

**"模式被改成摄像 / 无声 / 网格"我们没有他的对应记录**（他这套 0023 线不写相机行，O7）。
我们 navv50 的当前卡其实也没开相机行（`REAL=0` / `P9REAL=0`，`page0_live.h:26`），所以最可能是：

1. **`MUTEKEY=0`**（卡上）—— 菜单键全部漏给相机，方向键/MENU/SET 同时驱动相机自己的 UI；
   操作者以为在按我们的菜单，实际也在相机菜单里移动/确认。**方向键异常、误触相机菜单改设置
   （模式/快门声/网格）最可能走这条**（未证，但机制闭合：我们的解码与相机解码共用同一个键词）。
2. **`OSDOFF=0 / OSDMENU=1`** —— 菜单级 OSD；我们自己 issue #2 已用真机证明 GX9 上（我们实现）
   菜单级压制**不通**（对焦框仍在），整趟关才有效。相机 OSD/网格类叠加在我们冻结帧上面，
   正好是"回放网格"的样子。
3. **`HOLD=1800000`（30 min）** —— 退出路径一旦失败，冻结画面挂很久，用户看到的是死机，
   也放大"菜单开着关机"的残留窗口。

他对应的做法正好是：**`KEYFILTER=1`（mask 层，group D 只清 Fn2）+ `OSDOFF=1`（整趟关）+
300 帧/15 s**。

---

## 5. 五条可抄结论（★ = 我建议先抄的三条）

**★1. 退出键的"最后一口气"要留到键松开（0028）。**
退出时不要立刻恢复按键过滤；把 mask **缩窄到只剩退出键**（Fn2），站点继续装着，
由**驻留键钩**在"键完全松开 +150 ms"（2 s 上限）释放；`record_writer` 的命令键组只清 Fn2，
电源/快门位不动。判据：`kfg=` 字段 + "退出不再弹 Q.MENU"。
→ 我们 navv50 的 `nova_release_run()` 里 `mute_release()`（`navanav.c:2800`）是立即恢复，
**这条直接对应我们的 Q.MENU/串键**。

**★2. 选择性键过滤常开 + OSD 整趟关（`KEYFILTER=1` / `OSDOFF=1`）。**
他的 keyfilter 在 **mask 层**过滤（`0x041B4F6C`），默认 mask 含 Fn2、**绝不动电源/快门**；
OSD 用 `OSDOFF=1` 整趟关（applier `0x0407F9AA` → 28 B tramp `0x03E9F0C8`，退出
`osd_off_disarm(1)` 重放 11 字记录）。
→ 我们卡上 **`MUTEKEY=0`**（等于没过滤）且 **`OSDOFF=0 / OSDMENU=1`**（菜单级）。菜单键漏给相机、
相机 OSD/网格透出，正是"方向键异常 / 回放网格"最可能的路径（未证）；**整趟关 OSD 我们自己
issue #2 已用真机验证有效**（`osd0=0x10001C40`、`+0x1CC` bit0=0、对焦框消失）。

**★3. 双层残留恢复：entry 的 `leftover_recover` + `hook_swap` 首句的 tick 倒退守卫（0015/0017）。**
判据是"本版会写的精确字"和"tick 从 0 重来"；动作是"只恢复、不重放、不写卡、不 compose"；
日志 `left=` / `stale=` / `prevopen=`。
→ 我们只有 entry 的 `nova_boot_guard()`；旧钩子若在 entry 之前动作（菜单开着关机），我们抓不到。
**这条对应我们的白屏/残留问题**。

**4. apply 钩子与表解耦 + 站点"收养/重指"（0014/0025/0026）。**
prepare 失败也装钩（`apprep=`）；站点已是自己的 B.W 就 adopt，只刷新 relay 字面量
（换构建后旧字面量会跳进新镜像中间）；release 只在"本版 armed"时写回。
→ 我们 `lut3d_hook_install()` 把"表就绪"当安装前置；一次卡读失败 = 整趟无 LUT。

**5. 单表缓存 + 有界重试 + pending 选择 + generation（0018/0027）。**
任务上下文读；3 次 × 2 ms；整包一次重试；`want` 保持 3 次调用；失败关闭不半加载；
页面按 `(count, generation)` 重建；强度写后读回。多表用 S5L 17³ + 4 槽缓存
（切换 ~20 KB/纯内存），别预载 12 张（issue #2 他明确劝退：entry 里 12 次读卡，失败一次整趟没 LUT）。

**结构性规则（不是改动，是边界）：菜单不写相机设置行（O7 + 0003）。**
他的 `nav_cs_write()` 对所有行 `verified=0` → 拒绝，菜单只改 NOVA 自己的设置。
→ 我们当前卡 `REAL=0/P9REAL=0` **已经是等价状态**（`p0_commit` 入口直接返回）；不要为了"相机页
真写"随手开 `REAL=1`；若开，按他的标准"verified=0 一律拒绝"，并把 Color Space / Picture Mode /
长曝 NR / 防闪烁一类高风险行移出默认可写面。

---

## 6. 我们该改什么（按优先级，落到文件/函数）

> 前提：真机未跑；以下改动需要静态门禁 + 一轮真机（LUT 生效 / Fn2 退出 / 菜单键不漏 / 相机设置不变）。

### P0-A. Fn2 退出：把"立即恢复"改成"缩窄 + 延迟释放"

- 位置：`port/gx9/navv50/navanav.c:2787` `nova_release_run()` → `:2800` `mute_release()`。
- 做法：
  1. `mute_key2.h/c` 增加 `mute_key2_set_mask(u32)`（只改 `g.mask`，不写站点）；
  2. 退出按下时 `mute_key2_set_mask(MUTE2_K_BACK)`（只留退出键），`st.kf_grace=1`；
  3. 在驻留键钩（`away_kp_task`/`wdfed` 那条键采样，或 `nav_keyhook_event` 等价物）里
     "`kw==0` 连续 150 ms 或 2 s 上限"后 `mute_key2_release()`；
  4. `rep_score()` 在 grace 期间跳过 MUTE2_SITE 审计（否则误报 `rbad=1`）。
- 判据：退出不再弹相机 Q.MENU/菜单；`kfg=` 短暂 1 后回 0；新按 Fn2 仍能开相机 Q.MENU。

### P0-B. 键过滤常开 + OSD 整趟关（对应"方向键异常/回放网格/相机 UI 泄漏"）

- 位置：`cardconf/NOVAHOLD.CFG`（`MUTEKEY=0` → `2`；`OSDOFF=0/OSDMENU=1` → `1/0`）+
  `navanav.c` 的 `osd_off_install()` 调用路径。
- 做法：先只开默认 mask（六个菜单键，含 Fn2，不含电源/快门）；确认快门/电源不受影响后再谈扩展。
  OSD 要挪到**安全上下文**（entry 或 watchdog 任务）做整趟安装——`osd_off_install()` 取
  spinlock 0x13 + 调固件 visibility builder，**不能在按键任务里装**（我们 issue #2 的锁风险）。
- 判据：对焦框消失（`osd0` bit0=0）；菜单按 5 分钟，相机自己的 UI 不跟着动；回放无网格叠加。
- 备注：相机行写入保持现状（`REAL=0/P9REAL=0`）即可；不要为了"功能完整"开 `REAL=1`，
  除非单独一张卡做单变量真机对照。

### P0-C. 钩子内 tick 倒退守卫（补第二层残留恢复）

- 位置：`navanav.c:3498` `hook_swap()` 开头（`st.last_hook = p_ticks()` 附近，:3506）。
- 做法：`if (st.t0 && (int)(p_ticks() - st.t0) < 0) { st.stale++; nova_leftover_recover(); restore_site(...); st.done=1; return 0u; }`
  ——只恢复、不 compose、不写卡、不 `log_final`（或只写 `stale=`/`prevopen=`）。
- 注意：我们的 `fuse_tick`/`away_pass_state`/`st.done` 语义比他的复杂，先做"只恢复 + 放行 +
  置 done"，不要顺手做别的。
- 判据：菜单开着关机 → 下次开机第一趟日志 `stale=1 prevopen=1`（或 `2/3`）且取景正常。

### P1-D. LUT 安装与表解耦 + pending

- 位置：`port/gx9/navv50/lut_hook.c:591` `lut3d_hook_install()`、`navanav.c` entry 的
  `lut3d_init()/lut3d_card_reload()` 调用点。
- 做法：站点形状校验通过就装钩（即使 `lut3d_ready()==0`），`apprep=` 记录；
  entry 读表失败保留 `want` 并在 3 次调用内 pending；`lut3d_hook_release()` 仍只写自己的字。
- 判据：卡读失败的一次开机里 `apst=0` 但 `apprep!=0`，之后菜单选表 `apwrite` 增长。

### P1-E. 卡 I/O 上下文门禁（静态）

- 位置：`port/gx9/navv50/check50.sh`（或 `test_navv50_merge.py`）。
- 做法：钉死"`hook_swap` 函数体内不得出现 `p_fopen/p_fread/p_fseek/p_file_read`"，
  以及 `st.ready` 不得在 `hook_swap` 内写（我们已有类似，但 film/强度 SET 路径要一起查）。
- 判据：静态断言；film 页按确认不再复位（我们 issue #2 的 `filmpend=0` 场景）。

### P2-F. 冻结预算

- 位置：`cardconf/NOVAHOLD.CFG` 的 `FRAMES=6000/HOLD=1800000`。
- 建议：先降到 `FRAMES=300 / HOLD=15000`（他值）做一轮对照；确认退出路径可靠后再放宽。
- 理由：退出失败时 30 分钟的冻结画面 = 用户眼里的死机；也放大"菜单开着关机"的残留窗口。

---

## 7. 共享 104 B 槽位的冲突（重要发现，必须写进协作结论）

他 issue #2 已经提醒：双方都假设"没有别的写者"，这个假设不成立。我们逐行核对了双方代码，
发现**不是潜在冲突，是已经能互相骗过**：

| 地址 | 他们的租户 | 我们的租户 | 冲突 |
|---|---|---|---|
| `0x03E9F098 +0..47` | swap stub 48 B | swap stub 48 B（`sites.h:78`） | 同址同用途，两边都要求 0xFF/自己的形状 |
| `0x03E9F0C8 +0..27` | OSDOFF 可见性 trampoline 28 B | 同（`osd_off.c:21`） | 同址同用途 |
| `0x03E9F0E4 +0..7` | **keyfilter thunk**：`00 4b 18 47` + 字面量 | **`MUTE2_THUNK`**：`00 4b 18 47` + 字面量（`mute_key2.h:80`） | **同址、同指令字、同"写 +4 字面量"**。我们 `mute_key2.c:176` 在 step (d) 只比较 `p_peek32(MUTE2_THUNK) == 0x47184B00`（= 他 thunk 的同一字）就放行；`mute_key2_slot_matches()`（`mute_key2.c:276–286`）在 `g.installed==0` 时对**任意**同指令字返回 1（连字面量都不看）；随后 `mute_key2.c:184–186` 把 +4 改成**我们的** handler。他 `slot_is_our_stub()` 看到的也是同样的 8 B 形状 → 会认成他的。**谁后装谁劫持对方的跳转目标**（A 级，代码可复核） |
| `0x03E9F0EC` | **20 B LUT apply 蹦床**（`DF F8 00 F0` + 字面量） | **8 B `LUT_STUB`**（`0xF000F8DF` = `ldr.w pc,[pc,#0]` + 字面量，`lut_hook.h:56`） | **同址、同首字**。我们 `stub_is_ours()` 只比较前 4 B + 字面量落在 `0x00A13001..0x00B13001`（`lut_hook.c:204–216`）；他的镜像**同一链接基址 `0x00A13000`**，所以我们的"范围检查"也骗不过；`mute_key2_slot_matches()`/`lut_hook_slot_matches()` 又都被 `navanav.c:2591 slot_is_our_stub()` 当作"整槽是自己的"的一环。会互相当成自己的 trampoline 并改写字面量 |
| `0x04758010` | LUT3D relay（12 B，实验/默认关；但 0013 的 apply 钩子用它） | 不用 | 他 issue #2 说"0x04758010 是 LUT3D relay（实验，默认关）"；但 `0013:535` 的 apply 钩子注释明确用它。口径冲突，**未证**哪个是现行 |
| `0x04758020` | UI relay（`UIHOOK=1` 原型） | 不用 | 他说不会碰；建议写进槽位表 |

**建议（不改公开面）**：
1. 我们在 `mute_key2_install()` step (d) 增加"**字面量必须落在我们镜像的符号范围内**"检查
   （或直接比较完整 8 B，包括 `+4` 是否为 `gx9_mute2_entry|1`），不满足就 `MUTE2_WHY_SLOT` 拒绝；
   同样给 `LUT_STUB` 加完整 8 B 比对（现在只比前 4 B + 范围）。
2. 我们的 `nova_boot_guard()` 不把这两个槽（`0x03E9F0E4/EC`）当站点恢复——它现在也没列；
   但 `slot_is_our_stub()` 的"可 wipe"判定要更严（完整比对 48 B + 两个可选形状 + 字面量归属）。
3. 与 FuchaZ 对齐一张槽位表（他给了当前四项已占满：+0x00 48 / +0x30 28 / +0x4C 8 / +0x54 20）；
   在达成协议前，**双方都只清"自己的精确字"，不清整槽**（他自己的建议）。

---

## 8. 未证 / 局限

1. **我们没有跑真机**。所有"他真机通过"都是引用 `PROGRESS.md` / issue #2 / 用户口述（C 级）。
2. **序列不自足**：`0001–0007` 能在 `18e93af` 上干净应用；`0008` 起失败，`0011+` 是快照式普通
   diff，`0018` 才整文件重写 `nav_lut.c`，`0013` 整文件重写 `nav_lut_img.c`。**没有完整树**，
   目标行号是"生成补丁那一刻"的行号，不是某个可 checkout 的 commit。
3. `0009/0010/0027/0028` 是 `---/+++` 无 `index` 行的普通 diff，无法从 blob 校验归属；
   内容以补丁文本为准。
4. **"模式被改/无声/网格"的根因未证**：本文给的是机制候选（相机行写入面 + `MUTEKEY=0` 键泄漏 +
   菜单级 OSD + 30 min 冻结），不是定案；需要一轮真机单变量（先关 P0L1/P9L1 + 装 keyfilter）。
5. **Fn2/Q.MENU 的相机内部时序**（record 构建 vs Q.MENU 处理）来自他 0028 的注释和真机结果，
   我们没有反汇编/上机复现；但双方代码结构差异（立即 release vs 延迟 release）是 A 级。
6. `0x04758010` 的用途在他的 issue 回复和 0013 注释之间**口径冲突**（见 §7），标未证。
7. 他的 `nav_lut_tramp.S / nav_lut_apply_tramp.S / keyfilter.S` **不在补丁里**（只被引用），
   汇编实现细节（寄存器保存清单）未读到；本文只写契约（r0=sec, r1=LR, 重放 prologue, 回
   `0x8403E996` / `0x041B4F70`）。

---

## 9. 文件清单

| 路径 | 内容 |
|---|---|
| `patches/0001..0028-*.patch` | 他的 28 个补丁（**只读**，sha256 见下） |
| `patches/SHA256SUMS.txt` | 28 个补丁的 sha256 + 大小（2,601,078 B） |
| `patches/README.md` | 拉取来源、只读声明、序列不自足的说明 |
| `docs/PROGRESS.md` 等 | 他的 `PROGRESS.md` / `docs/analysis` / `docs/rescue` / `docs/status` 快照（只读参考） |
| `docs/patches-README.md` | 他的补丁集说明（基线 `18e93af`、逐号说明） |
| `.raw/issue2.txt` | issue #2 全文（我们团队问 + FuchaZ 答，含 LUT 上下文/104 B 槽位/冷启动/seal） |
| `.raw/analysis/nav_lut_0018.c` | 从 `0018` 抽出的 `nav_lut.c` 新全文（445 行，供比对） |
| `.raw/analysis/nav_lut_img_0013.c` | 从 `0013` 抽出的 `nav_lut_img.c` 新全文（972 行，供比对） |
