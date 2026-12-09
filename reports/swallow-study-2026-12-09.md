# SWALLOW 研究：对方的「按键静音」是什么、能不能治我们的帧率、我们要不要做

> 生成：2026-12-09 · 角色 `swallow-study` · 项目 NOVA-GX9（Panasonic DC-GX9）
> 只读输入：`out/gx9_dec/03_program.bin`（base **0x03E80000**）、`out/GX9LDR_NAVV4.BIN`、
> `port/gx9/navv4/**`、`reports/latency-2026-12-08.md`、`reports/keyswallow-2026-12-08.md`、
> 14 份真机日志、对方仓库 `FuchaZ/gx9-firmware-lab`（按需 API 取文件，**未 clone**）
> 新增（只写这两处）：本文件、`out/swallow-study/` 下的 5 个脚本 + 抓取副本 + 运行输出
> **未改** `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、桌面卡包。
>
> 等级：**A = 字节/指令级可复跑**；**B = 强推断**；**C = 未证实/未定位**。
> 对方仓库自己的证据另标：**A′ = 他们仓库里可直接读的原始材料**（patch 源码/真机日志/原始计数，可复算）；
> **B′ = 他们在文档里的断言/解释**。

---

## 0. 一页纸（先看这张）

| # | 问题 | 结论 | 等级 |
|---|---|---|---|
| **1** | 他们的 SWALLOW 到底改了什么？ | **两处原地 4 字节代码补丁**：按键发布者 `0x041B4EE4` 入口 `30 b5 85 b0` → `01 20 70 47`（`movs r0,#1; bx lr`，假「发布成功」）；触摸事件构造器 `0x041F8A8A` 入口 `2d e9 f7 4f` → `00 20 70 47`（`movs r0,#0; bx lr`，假「无新事件」）。CFG `SWALLOW=0..3`，默认 0。**不是钩子，不走 trampoline，就是一次对齐的 32 位写 + 回读**。实现公开在 `patches/gx9-nova-menu/0002-…patch`（3218 行，含 `keyswallow.c/.h` 全文）。 | **A**（我们独立复核 22/22） |
| **2** | 和我们「写 0 无效」的结论矛盾吗？ | **不矛盾，而且正好落在我们指出的消费面上**。我们否定的是写 **`0x062191A8`（mask）**；他们做的是我们报告 §5 方案 4 指的那个函数——但我们当时说的是「清 `key+0x50/+0x58` 记录」，他们改成**把发布者函数入口改成 return 1**，更干净：不 memcpy、不发 `msg 0xE8001`、不碰 0x54 字节记录里的状态字。我们的结论要**细化一条**（写点从「记录」改成「函数入口」），不需要翻案。 | **A**（消费面）+ **B**（语义） |
| **3** | 能不能解释/治好我们的帧率？ | **能，且已有真机旁证**。同一把尺子复算：他们 `SWALLOW=0` **6.19 fps**（keys=50）→ `SWALLOW=3`仅按键 **19.62 fps**（keys=63）→ 按键+触摸 **23.37 fps**（keys=85、edits=19）。23.37 已经贴着我们非交互组的 **23.77 ± 0.24 fps** 天花板。我们的交互组是 11.85 / 6.42 / 3.49 / 1.66 fps——**预期回到 20–24 fps**，最坏等待从 604 ms 降到 ~42–50 ms（翻页另加 46 ms 重合成）。但这是**非受控 A/B**（不同构建、不同会话），必须我们自己做一次同序列 A/B 才能定案。 | **B+**（强证据） |
| **4** | 风险边界？ | **全静音**：hold 期间 DISP / PLAY / AE-LOCK / REC / Fn 都到不了相机（我们自己的解码仍在，因为读的是 mask）；**raw-ADC 组合键旁路不覆盖**（`0x041B5DCE..` 那组谓词仍可能触发相机动作）；触摸首飞签名失败→**AF 框仍被触摸唤起**，修好后 README 声明不再唤起但 `PROGRESS` H6 仍写「待复验」→ **未证实**；DISP 安全启动/电源/录像中的按键**未实测**，静态推理低风险但有前提。 | **B/C** |
| **5** | 最小方案？ | CFG **`MUTEKEY=0/1` 默认 0**；`entry()` 里 `osd_off_install()` 之后安装（`navanav.c:1491-1496` 后）；**4 条退出路径**先 `mutekey_release()` 再 `osd_off_disarm(1)`（`:874`、`:893`、`:1503`、`:1518`）；身份校验（入口+邻字，尾部 bl 只记不判）→ 写 4 字节 → dcache clean + icache invalidate → 读回（失败重试 1 次）→ 恢复只在站点还持有我们的补丁字时做 → 恢复前最多等 60 ms 到「quiet」。**`MUTEKEY=1` 必须要求 `KEYADDR == 0x062191A8`**（读不到就不许静音）。 | **A（设计）** |
| **6** | 怎么证明不改我们自己的按键解码？ | 两条数据路径不同：我们每帧读 **mask `0x062191A8`**（`key_scan 0x041B59F0` 写），补丁砍的是**下游发布者 `0x041B4EE4`**；`key_scan` 的调用点 `0x041B5C12` 在发布者 `0x041B5CA0` **之前**。静态：载荷 BIN 里对 `0x041B4EE4/0x041B4F16/0x041F8A8A/0x062191A8` 的 4 字节字面量**各 0 次**。动态：unicorn 已经证明补丁只改 4 字节、不写内存、调用者走「成功臂」清 latch；对方的真机日志 `keys=63/85` 是**活证据**——静音期间我们自己的解码照样出键。 | **A** |
| **7** | 做还是不做？ | **做，阶段 1 只做按键**（`MUTEKEY=1`），默认关，先飞一次 A/B。**阶段 2 触摸单独评估**（需要 `fw_down`/`touch_hold` 语义，不是 4 字节能解决的），在 H6 复验之前不碰。**绝不写 mask，也不写记录**。 | — |

**一句话**：对方没有推翻我们的分析——他们把我们指出的「唯一可能真的挡住相机」的那条路，从「清 `key+0x50` 记录」升级成「把发布者入口改成 `return 1`」，并且用真机把 **6.19 fps 拉回 23.37 fps**（同口径、键更多）。这正好补上我们 `latency-2026-12-08.md` 里那个 C 级缺口：**按键之后的停帧在下游，不在我们身上，也不在 `key_scan` 上**。

---

## 1. 方法与证据来源

### 1.1 只读、不 clone

对方仓库 ~900 KB，但无关文件多。全部按需走 `api.github.com/repos/.../contents/<path>`（`Accept: application/vnd.github.raw`）；
本机实测 `raw.githubusercontent.com` 会卡住（>120 s），所以脚本里不用它。

```bash
python out/swallow-study/fetch_upstream.py      # 下载/校验（8 个文件，sha256 钉死）
python out/swallow-study/extract_0002.py        # 从 0002 patch 抽出 keyswallow.c/.h 等
python out/swallow-study/verify_sites.py        # 我们自己的镜像独立复核（22 项）
python out/swallow-study/patch_semantics.py     # unicorn 跑补丁语义（U1–U5）
python out/swallow-study/fps_recompute.py       # 14 份我们的 + 3 份他们的日志同口径复算
```

抓取清单与 sha256 见 `out/swallow-study/fetch_upstream.py` 的 `MANIFEST`；运行输出在同目录
`verify_sites.out` / `patch_semantics.out` / `fps_recompute.out`。

### 1.2 时间线核实（对方给的日期有两处偏差，先纠正）

| 提交 | UTC | +0800 | 实际内容 |
|---|---|---|---|
| `e64960c93b` | 2026-12-09 01:15:52Z | 09:15 | **新增 patch 系列**；`0002-…SWALLOW…patch`（3218 行）在这里，**实现本体** |
| `ecaa906405` | 2026-12-09 01:35:22Z | 09:35 | 加 SW0 真机日志；消息写 `pages=12, pagesw=19, page=9`，日志里 `keys=50 edits=7`（「61 行」是 12 页/61 行的页面模型，不是日志行数） |
| `c134f2f6f2` | 2026-12-09 01:42:45Z | **09:42**（不是 02:12） | 只加 **20 行日志 + 文档**，**没有代码**；消息才是 `SWALLOW=3 … keys muted (kswinst=1), touch sig mismatch (kswst=0x43)` |
| `44461a8465` | 2026-12-09 02:12:29Z | 10:12 | 加 `0005 trim`、`0006 触摸签名修复`、`0007 AWAY` |
| `e9a7f41159` | 2026-12-09 02:12:42Z | 10:12 | 记录 trim 产物哈希 |

> 结论：**实现不在 `c134f2f` 里**，在 `e64960c` 的 `0002` patch 里；`c134f2f` 是「结果与日志」提交。
> 这不影响结论，但引用时要引对。

### 1.3 我们自己的独立复核（不引用他们的结论）

`verify_sites.py` 只读 `out/gx9_dec/03_program.bin`，重新算了他们 0002 里的**每一个**地址/字面量假设：

| 复核项 | 结果 |
|---|---|
| `0x041B4EE4` 入口字 | `0xB085B530`（`30 b5 85 b0` = `push {r4,r5,lr}; sub sp,#0x14`），4 字节对齐 ✅ |
| `0x041B4EE8` 邻字 | `0x24004605`（`mov r5,r0; movs r4,#0`）✅ |
| `0x041B4F16` 尾部 | `0xFEEDF065`（`bl 0x0421ACF4`）✅ |
| `0x000E8001` 字面量 | 整幅 **9,895,936 B 只出现 1 次**，在 `0x041B51E8`，由 `0x041B4F02 ldr r0,[pc,#0x2e4]` 装载 ✅ |
| `0x041B4EE4` 的 BL 调用者 | 恰好 **2 个**：`0x041B5CA0`（按键任务体）、`0x041B60E8`（命令键路径 `0x041B609E`）✅ |
| `0x041B4F22`（发布谓词）调用者 | 恰好 1 个：`0x041B5C96` ✅ |
| `0x041F8A8A` 入口 | `0x4FF7E92D`（`push.w {r0,r1,r2,r4-r11,lr}`）✅ |
| `0x041F8A8A+4 / +8` | `0x46162500` / `0xF0064604` ✅ |
| `0x0102EBA9`（`sub.w r1,sb,r2`，0006 的稳定身份字） | 在 `+0x1A` ✅ |
| `0x041F8A8A` 的 BL 调用者 | 恰好 1 个：`0x041F8E54`（在 `touch_scan 0x041F8DB4` 内）✅ |
| 调用者「成功臂」形状 + latch 地址 | `bl 0x041B4F22; cbz; ldr/adds; bl 0x041B4EE4; cbz; strb r5,[r4]; str r5,[r4,#0x2c]`；`0x041B5BF8 ldr r4,[pc,#0x304]` 的字面量 `0x041B5F00 = 0x05ECAC60`，所以写的是 **`0x05ECAC8C`** ✅ |
| 我们载荷 `out/GX9LDR_NAVV4.BIN` 对两个站点的引用 | `0x041B4EE4` / `0x041B4F16` / `0x041F8A8A` / `0x062191A8` 字面量**各 0 次** ✅ |

**22/22 全部通过**（`out/swallow-study/verify_sites.out`）。这说明：**他们的补丁可以直接用在我们这份镜像上**，
不是「另一个固件版本」的地址。

> 同时记一个**他们的内部矛盾**（对我们阶段 2 很重要）：`0x041F8A8A` 是 **2 mod 4**（只有 2 字节对齐），
> 而 0006 patch 的注释说 `p_peek32` 的未对齐读「would fault on this core」，可 0006 的代码仍然
> `p_peek32(KSW_TOUCH_SITE)`。他们真机 trim 日志又显示触摸站点安装成功（`kswinst=3`）。三者不能同时为真。
> 阶段 2 若做触摸，**先做一次只读探针**把 `0x041F8A8A` 的 32 字节原样读回日志，再谈写。**C（未证实）**

---

## 2. 他们的实现到底是什么

### 2.1 位置与文件

| 项 | 值 |
|---|---|
| 仓库 | `FuchaZ/gx9-firmware-lab`（public，`main`） |
| 实现载体 | `patches/gx9-nova-menu/0002-feat-navv5-pages-SWALLOW-input-isolation-default-off.patch`（3218 行；新增 `port/gx9/navv4/keyswallow.c` 194 行、`keyswallow.h` 186 行、`keyswallow-integration.patch`、以及 `navanav.c` 的接线 hunk） |
| 触摸签名修复 | `patches/gx9-nova-menu/0006-fix-touch-site-signature-…patch` |
| 设计/风险文档 | `out-subagent-A-keyswallow.md`（36 KB，含 V1–V10 真机验收表） |
| 真机日志 | `out/hwlogs/20261209/NAVV5-12pages-SW0.NOVAHOLD.LOG`、`NAVV5-12pages-SW3.NOVAHOLD.LOG`、`NAVV5-trim-SW3-kw3.NOVAHOLD.LOG` |
| 状态 | `README.md`、`PROGRESS.md` |

> 注意：他们仓库的**工作树里没有** `port/gx9/navv4/keyswallow.c`——那是打给**我们仓库**（baseline `18e93af`）的 patch 内容。
> 所以「源码是否公开」的答案是：**公开，以 patch 形式公开，可逐行读**，不是二进制黑盒。

### 2.2 按键站点：把「发布者」改成假成功

**改的是代码，不是数据**：`0x041B4EE4` 是按键记录的**发布者函数入口**（我们 `keyswallow-2026-12-08.md` §2.4 的同一个函数：
`memcpy(缓冲, key+0x50, 0x54)` → `msg_snd(0xC1, 8, 0xE, …)`，消息 id `0x000E8001`）。

```
原始:  041b4ee4  30b5        push {r4,r5,lr}
       041b4ee6  85b0        sub  sp, #0x14
       ...
       041b4ef2  36f033fc    bl   0x041EB75C      ; 拿消息缓冲
       041b4efa  5422        movs r2, #0x54
       041b4efe  fcf7daee    blx  0x041B1CB4      ; memcpy(缓冲, key+0x50, 0x54)
       041b4f16  65f0edfe    bl   0x0421ACF4      ; msg_snd(0xC1, 8, 0xE, 0xE8001)

补丁:  041b4ee4  0120        movs r0, #1
       041b4ee6  7047        bx   lr
```

- 写的是 `0x47702001`（`01 20 70 47`），**一次对齐的 32 位 store**；
- 写后 `dcache_clean(site,4)` + `icache_invalidate_all()`，再 `p_peek32(site)` 回读，失败重试 1 次；
- 站点不匹配（入口/邻字/尾部任一不对）→ **一个字节都不写**，返回 `KSW_WHY_KEY_SIG=0x41`。

**为什么必须返回 1 而不是 0**（这是整个设计最关键的一处，他们做对了）：

```
041b5c96  bl   0x041b4f22      ; "有没有要发布的键？"（读 key+0x50 的 +4/+8/+0xc）
041b5c9a  cbz  r0, 0x041b5ca8 ; 没有 -> 清 latch 返回
041b5c9c  ldr  r0, =key
041b5c9e  adds r0, #0x50
041b5ca0  bl   0x041b4ee4      ; <-- 我们打的补丁
041b5ca4  cbz  r0, 0x041b5cae ; r0==0 -> 回滚臂；r0!=0 -> 成功臂
041b5ca6  strb r5, [r4]        ; 成功臂：mgr[0] = 0
041b5ca8  str  r5, [r4, #0x2c] ; 成功臂：busy latch 0x05ECAC8C = 0
```

- 返回 **1** → 走成功臂 → 固件**自己**把 `0x05ECAC60+0x2c = 0x05ECAC8C` 清 0。这就是我们旧报告
  §8 里「GX9 是否有 G9 那样的 key/touch busy latch：**未定位**」的答案；
- 返回 **0** → 走 `0x041B5CAE` 回滚臂：把 `key+0xA4` 的 0x54 字节 memcpy 回 `key+0x50`——每 tick 回滚一次，键永远发不出去也清不掉。

> 我们已经在 unicorn 里把这两条臂都跑出来了（`patch_semantics.py` U3/U4）：
> 返回 1 → 执行 `strb`/`str`、**不**进 `0x041B5CAE`；返回 0 → 必进回滚臂。**A**。

### 2.3 触摸站点：把事件构造器改成「无新事件」

```
041f8a8a  2de9f74f   push.w {r0,r1,r2,r4-r11,lr}   ; 触摸事件构造器（22 B 记录 -> msg 0xE8410）
...
041f8e54  bl 0x041f8a8a                            ; 唯一调用者，在 touch_scan 0x041F8DB4 内
```

补丁 `0x47702000`（`00 20 70 47` = `movs r0,#0; bx lr`）→ `touch_scan` 的返回值就是构造器的返回值，
任务体因此**不发送 `0xE8410`**；`touch_scan` 自己的 4 态机、13 字节设备读、`0x41BE292` ack 照常跑。

### 2.4 `SWALLOW=0..3` 的语义与生命周期

| 值 | 含义 | 站点 |
|---|---|---|
| **0** | 关闭（默认；一个字节都不写） | — |
| **1** | 只静音按键 | `0x041B4EE4` |
| **2** | 只静音触摸 | `0x041F8A8A` |
| **3** | 两者都静音 | 两个站点 |

生命周期（`keyswallow-integration.patch` 的接线）：

- **安装**：`entry()` 里、`osd_off_install()` 之后、重读记录/绘制之前；
- **释放**：4 条路径全部先 `keyswallow_release()`，再 `osd_off_disarm(1)`，再 `unhook()`：
  1. 预算/`HOLD` 到时的正常退出；
  2. NAV 里按 BACK；
  3. `entry()` 重读记录失败（fail-closed）；
  4. `entry()` 绘制前像素检查失败（fail-closed）。
- 安装失败**不拒绝飞行**（菜单比静音重要），只记 `kswreq/kswinst/kswst`。

### 2.5 日志字段：他们怎么判定成功

| 字段 | 含义 | 成功值 |
|---|---|---|
| `kswreq` | CFG 请求的位（1=键，2=触摸，3=两者） | 3 |
| `kswinst` | **实际 patch 成功且回读一致的位** | 3（或部分 1/2） |
| `kswst` | 0=ok；`0x41` 键签名不符；`0x42` 键写/回读失败；`0x43` 触摸签名不符；`0x44` 触摸写/回读失败；`0x45` 键恢复失败；`0x46` 触摸恢复失败 | 0 |
| `kswq` | 释放前最多 60 ms 的「安静」等待是否看到 quiet（mask==0 且 record 的 +4/+8/+0xc 全 0） | 1 |
| `kswm` | 释放时 `0x062191A8`（mask）的值，**只读** | 0 |
| `kswl` | 释放时 `0x05ECAC8C`（busy latch）的值，**只读** | 0 |
| `kswtsig` / `kswtst` / `kswt0..7` | 0006 加的触摸签名诊断（失败时抓 32 字节原始值） | `kswtst=1`，`kswtsig=0`，`kswtN=0` |

三份真机日志的原始值：

| 日志 | frames / held_ms | fps | keys | pages | pagesw | edits | kswreq | kswinst | kswst | kswq | kswm | kswl |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `NAVV5-12pages-SW0` | 373 / 60216 | **6.19** | 50 | 12 | 19 | 7 | 0 | 0 | 0 | 0 | 0 | 0 |
| `NAVV5-12pages-SW3` | 769 / 39199 | **19.62** | 63 | 12 | 27 | 2 | 3 | **1** | **67 = 0x43** | **1** | 0 | 0 |
| `NAVV5-trim-SW3-kw3` | 1403 / 60027 | **23.37** | 85 | 10 | 48 | 19 | 3 | **3** | **0** | **1** | 0 | 0 |

- **SW3（12 页）**：按键补丁成功、触摸签名 0x43 失败（部分安装）→ commit 消息「keys muted … matrix-key bleed gone」，
  同一份文档同时写「**touch still drives AF box**」；
- **trim（10 页）**：两个站点都成功（`kswinst=3 kswst=0`）→ `README.md:61` 声称「触摸不再唤起对焦框」，
  但 `PROGRESS.md` 的 H6 仍写「触摸隔离复验：点屏不再改对焦区域 | `kswst=0` 已成功 | 低」——**待复验，未证实**。

### 2.6 触摸签名 0x43 是怎么回事，0006 改了什么

- 旧签名 `KSW_TOUCH_SIG3=0xF0064604` 里嵌了 `bl 0x041F8A94 -> 0x041FF84A` 的**第一半字**。
  Thumb-2 BL 的 imm10 就在这个半字里；只要被调用的 8 字节访问器移动 ~590 B，imm10 从 6 变 7，字就变了；
- 0006 把判定改成**重建不会移动的部分**：入口 `0x4FF7E92D` + 邻字 `0x46162500` + 在前 0x40 字节里
  半字步进搜身份字 `0x0102EBA9`（`sub.w r1,sb,r2`，我们的镜像在 `+0x1A`）；
- `SIG3` 仍然读，但**只写进日志**（`kswtsig` bit2），不再决定 patch 与否。

> 对我们的直接教训：**BL 立即数不是身份字**。我们在下面 §6 的设计里，按键站点只把「入口 + 邻字」当硬门槛，
> 尾部 `bl 0x0421ACF4` 只当诊断记录。

---

## 3. 和我们旧结论的关系：不矛盾，但要改一条

### 3.1 旧报告哪几条仍然成立

| 旧结论（`reports/keyswallow-2026-12-08.md`） | 等级 | 现在 |
|---|---|---|
| `0x062191A8` 不是相机消费面；唯一读者是按键任务自己的 bit0/1 读改写；相机读 `key+0x50` 记录 + IPC，另有 raw-ADC 旁路 | A | **不变**。对方 header 直接引用这份报告，并明确「不写 `0x062191A8`」 |
| 写 0 活不过下一 tick，且只骗到我们自己（伪 release/双触发） | A/B | **不变**。他们也没这么做 |
| `key_scan` 只写不读 mask；mask 在 tick 开头重算 | A | **不变**。他们的补丁不动 `0x041B58A6`/`0x041B59F0` |
| raw-ADC 组合键旁路（`0x041B5DCE..`）绕开 mask | A | **不变**，而且是他们静音的**边界**（§5.2） |
| GX9 是否有 G9 那样的 busy latch：**未定位** | C | **他们补上了：`0x05ECAC8C`**，由调用者的成功臂清 0。我们用镜像复核了调用者形状（`verify_sites.py` K5.2）→ **升级为 A** |

### 3.2 要改的那一条：写点不是「记录」，是「发布者入口」

旧报告 §5 方案 4 写的是：

> 「唯一可能真的挡住相机的写点，是在 `key_after()` 里、消息发出前清 `key+0x50/+0x58`」（风险中高）

方向是对的——**要挡的是 `0x041B4EE4` 这条发布路径**。但「清记录」有两个缺点：

1. 记录是 0x54 字节，`+0x30` 一带还有状态字；清前两个 word 的语义**未验证**（我们当时标了 C）；
2. 记录可能被别的写者每 tick 重写（我们报告 §8 说「键码字的写者未定位」）。

他们的做法**绕开了这两个问题**：不动记录，改发布者的**代码入口**——函数直接 return 1，
不读记录、不 memcpy、不发消息。所以：

> **修正**：写点从「`key+0x50` 数据」改为「`0x041B4EE4` 代码入口」。我们旧的「写 0 无效」结论不变；
> 变的是「唯一可行写点」的位置精度。这不是翻案，是把 B/C 级建议升级成 A 级可执行方案。

### 3.3 三条路线对照

| 写点 | 相机看得到吗 | 我们自己的解码 | 主要风险 | 结论 |
|---|---|---|---|---|
| `0x062191A8`（mask） | **否**：不是消费点，每 tick 被 `key_scan` 重算覆盖 | **破坏**：伪 release、双触发、组合键失效 | 低（数据），但自伤 | **不做**（旧结论） |
| `key+0x50/+0x58`（记录） | 可能，但记录里含状态字，语义未证 | 不影响 | 中高（0x54 字节结构、写者未定位） | **不做** |
| `0x041B4EE4` 入口（发布者） | **是**：整个 `msg 0xE8001` 消失 | **不影响**：mask 仍由 `key_scan` 写 | 中（代码段运行期写 + 缓存一致性） | **做**（他们已真机验证） |

---

## 4. 对我们的帧率：证据、机制、预期

### 4.1 同一把尺子复算（`fps_recompute.py`）

口径与 `reports/latency-2026-12-08.md` 完全一致：`period = held_ms / frames`，`fps = 1000 / period`；
`frames` 是载荷被 `eglSwapBuffers` 钩子调用的次数。

**我们的 14 份：**

| 组 | n | fps |
|---|---:|---|
| 非交互（无 KEYADDR 或没人按） | 10 | **23.77 ± 0.24**（23.39–24.31，周期 42.08 ms） |
| 交互（KEYADDR + 真按） | 4 | **11.85 / 6.42 / 3.49 / 1.66** |

**他们的 3 份（同一口径）：**

| 日志 | frames | held_ms | fps | keys | pagesw | edits | 静音 |
|---|---:|---:|---:|---:|---:|---:|---|
| SW0 12pages | 373 | 60216 | **6.19** | 50 | 19 | 7 | 关 |
| SW3 12pages | 769 | 39199 | **19.62** | 63 | 27 | 2 | 仅按键 |
| SW3 trim | 1403 | 60027 | **23.37** | 85 | 48 | 19 | 按键+触摸 |

- 6.19 → 19.62 = **×3.2**；6.19 → 23.37 = **×3.8**；
- 23.37 已经落在我们非交互组的天花板（23.77 ± 0.24）里；
- 注意 **trim 那场 keys=85、edits=19**，交互比 SW0（keys=50、edits=7）**更密**，帧率反而更高——
  这直接否掉了「多做事/多翻页导致掉帧」的解释，指向「**按键消息**导致掉帧」。

### 4.2 机制：停帧在下游，不在 mask，也不在 `key_scan`

因果链（与旧报告 §7.1 相容，但现在有真机旁证）：

```
物理键 -> key_scan 0x041B58A6（每 tick，写 mask） -> 按键任务 0x041B5BF4
        -> 发布者 0x041B4EE4 -> memcpy(key+0x50, 0x54) -> msg_snd(0xC1, 8, 0xE, 0xE8001)
        -> 相机 app 的 0xC1 队列循环（接收端 0x0421AE16/tbb；对方追到 0x03F6D59C 的 trace 分支）
        -> 相机 app 推迟下一次 eglSwapBuffers（我们量到的就是周期从 42 ms 掉到 155–604 ms）
```

- 我们每帧只读 mask（`navanav.c:885-890`），**不在这条链上**；
- `key_scan` 每 tick 照跑，**他们的 SW3 真机 23.37 fps 证明 `key_scan` 本身不贵**；
- 「抑制交换」本身也不是原因：SW0 也抑制了 372 次交换，仍然只有 6.19 fps；
- 唯一变化是**相机 app 收不到 `0xE8001`**，于是它的按键状态机不跑，swap 周期回到 42 ms。

> 这条链的具体停帧位置仍然没有指令级 trace（没有在 `0x041B4EE4` / `0x03F79538` 下断点），
> 所以机制本身是 **B（强证据）**；但「按键 → 停帧，静音 → 恢复」的**因果**已经是 **B+**。

### 4.3 对我们的预期

| 场景 | 今天（14 份日志） | `MUTEKEY=1` 之后（预期） |
|---|---|---|
| 没人按键 | 23.77 ± 0.24 fps | **不变**（补丁不参与空闲路径） |
| 按键交互 | 11.85 / 6.42 / 3.49 / 1.66 fps | **20–24 fps**（他们的 19.62 / 23.37） |
| 最坏等待 | 604 ms（1.66 fps）+ 46 ms 整页重合成 ≈ 650 ms | **~42–50 ms + 46 ms** ≈ 90–100 ms |
| 相机对键的反应 | 改驱动模式/自拍/AF 选区 | **不再有**（矩阵键全部挡住；组合键旁路除外） |
| 我们自己的按键 | 正常 | **正常**（读 mask，见 §7） |

**为什么 19.62 与 23.37 之间还有 17% 的差距**：19.62 那场**只静音了按键**，触摸签名失败、触摸仍进相机；
trim 那场两个站点都静音了。所以差距的候选是：① 用户碰屏（相机触摸处理仍会停帧）；② 27 次翻页的
整页重合成（每次 ~46 ms）；③ 会话/构建差异。对我们的阶段 1（只静音按键、菜单本身不用触摸）：
只要用户**不在菜单期间碰屏**，预期接近 23–24；若碰屏，可能回落到 ~20。这也是阶段 2 触摸的动机之一。

### 4.4 不确定性（必须写清楚）

1. **非受控 A/B**：SW0 与 SW3 是不同会话、不同点击序列；trim 还是不同构建（10 页 vs 12 页）。
   所以 6.19→23.37 是**强旁证**，不是控制实验。
2. **交互密度不同**：他们 50–85 键/60 s；我们最坏的 #14 只有 17 键/60 s 却 1.66 fps——
   说明我们的相机在某些按键上停得更狠（可能是组合/长按/编辑路径）。静音后这些路径**都不再发生**，
   方向上只会更好。
3. **我们的重绘仍在**：翻页 46 ms 的整页重合成是我们自己的成本，静音不会消掉它；
   「按了要等」的观感会从 650 ms 降到 ~90–100 ms，但不会变成 0。
4. **若帧率不回升**：说明停帧还有一条不经过发布者的路径（raw-ADC 谓词、或相机 app 的其它状态机），
   那时再查 `0x03F7901E` / `0x041B5DCE..`——这正好是一次可证伪的飞行。

### 4.5 验证方法

**离线能做的（本次已做 + 还需做）：**

| # | 做什么 | 现状 |
|---|---|---|
| V0 | 站点字/调用者/唯一性独立复核 | ✅ 22/22（`verify_sites.py`） |
| V1 | 补丁语义（返回 1 走成功臂、清 latch、不写内存） | ✅ ALL PASS（`patch_semantics.py`） |
| V2 | 只改 4 字节，mask 读点/写点/尾部不动 | ✅（`patch_semantics.py` U5） |
| V3 | 我们载荷对补丁站点 0 引用 | ✅（`verify_sites.py` K6） |
| V4 | 我们自己的解码不变（host/K9 断言） | ⏳ 实现后做（§7 T4/T5） |
| V5 | `MUTEKEY=0` 时 0 次写（行为 gate） | ⏳ 实现后做 |

**真机一次飞行（A/B）**：见 §8。判据一句话：**同一序列下 `MUTEKEY=1` 的 fps ≥ 20、
`keys=` 数量与 A 组同量级、相机对方向键无反应、退出后按键正常、日志 `kswst=0 kswq=1 kswl=0`。**

---

## 5. 风险与边界

### 5.1 全静音的边界（设计如此，不是 bug）

hold 期间，**所有矩阵键**都到不了相机：方向、SET、Fn1/Fn2、**DISP、PLAY、AE-LOCK、REC**。
我们自己的解码仍然看得到（读 mask），所以菜单照常可用；但「在菜单里按 DISP 让相机做某事」
这件事不再成立。要恢复相机功能，**退出菜单**即可。

### 5.2 raw-ADC 组合键旁路（静音不覆盖）

`0x041B5DCE..` 那组谓词**不读 mask、不读记录**，直接读 `0x0621933C` 的 ADC 原始值，自己解组合：
`0x00080080`（Fn1+Fn2）、`0x508`（AE+PLAY+UP）、`0x510`（AE+PLAY+DOWN）、`0x520`（AE+PLAY+RIGHT）、
`0x1010`（SET+DOWN + 窄窗）。命中后直接调 `0x0407E53C` 等动作。

- 单键导航（我们菜单的用法）**不会**命中这些集合——对方 header 明确论证过，且 SW3 真机
  「矩阵键串键消失」；
- 但**按住组合键**时仍可能触发相机动作。他们的 V6（SET 进 EDIT 后按住 SET 连按 ↓）**没有真机记录**。
- 对我们：菜单期间避免组合键；首飞加一条 V6 观察。**风险：低—中，未实测。**

### 5.3 触摸与 AF 框（他们自己也没定案）

- 首飞（12 页 SW3）：触摸签名失败 `kswst=0x43`，**触摸仍生效，点屏仍唤起对焦区域框**（commit 消息原文）；
- 0006 修好签名后：`kswinst=3 kswst=0`，`README.md:61` 声称「触摸不再唤起对焦框」；
  但 `PROGRESS.md` H6 仍写「触摸隔离复验」，且没有专门的「修好后 AF 框不再出现」的日志字段/照片记录。
- 机制上：`0xE8410` 是触摸事件消息，构造函数返回 0 → 消息不发 → 相机收不到触摸；AF 选区状态机
  理论上不会被唤醒。但**相机进入 AF 选区模式后，框可能由相机状态机持续绘制**（我们旧报告 §7 的次可能），
  所以「不发触摸事件」不等于「框一定不出现」。**C（未证实）**。
- 触摸还有**释放态**问题：`fw_down`（相机已看到按下、必须让它看到抬起）和 `touch_hold`（菜单打开前
  开始的触摸留给相机）上游 `fw.c:302-313` 有完整逻辑，**4 字节 return 0 的补丁没有**。他们的 V3/V4
  就是测这个，**没有真机记录**。所以我们阶段 1 **不做触摸**。

### 5.4 安全启动（按住 DISP 1 s）

- 安装点在 `entry()`（载荷被卡加载器调用、菜单要打开时），**不在加载/启动时**；
- GX9 的安全启动读键发生在 boot 更早的阶段，且大概率走 raw ADC/GPIO 而不是发布者；
- 但「载荷在 boot 阶段被调用」与「安全启动读 DISP」的先后**没有实测**。他们的 V9 也没跑。
- 设计上再加一道：`MUTEKEY=1` 只在 `entry()` 里装、且 `st.verdict=V_HOOKED` 之后；**不在 `main`/加载时装**。
- **风险：低（静态推理），未实测。**

### 5.5 电源键

GX9 是**机械拨杆/电源管理**路径，不是矩阵键，键码表里也没有「电源」。发布者静音不影响关机。
**未实测，但风险很低。**

### 5.6 视频录制中的按键

REC 是矩阵键 → hold 期间被吞。如果用户在录制中打开 NOVA 菜单，**REC 停不下来**，必须退出菜单再按。
我们的载荷目前是卡加载时打开菜单，正常不会在录制中；但这是**边界**，要写进卡包说明。
**风险：中（使用场景），不是崩溃风险。**

### 5.7 「我们退出了但静音没恢复」

这是最需要 fail-closed 的一条。设计：

1. **4 条退出路径全部先 release**，再 `osd_off_disarm(1)`、再 `unhook()`——顺序不能反：
   先恢复按键，再恢复 OSD，再把钩子摘掉；
2. release **只恢复「站点仍然持有我们的补丁字」的站点**（`p_peek32(site)==0x47702001` 才写回原字），
   别人改过/已经恢复过的站点不碰；
3. 写回后**回读**，失败重试 1 次；仍失败 → `kswst=0x45` 进日志（补丁留在 RAM，**断电即复原**）；
4. 恢复前最多等 **60 ms**（30×`dly_tsk(2)`）到「quiet」：`mask==0` 且 `record+4/+8/+0xc==0`，
   避免用户还按着键时恢复、相机在退出瞬间收到一条「按住」记录；
5. 补丁只写 **RAM 里的 program 副本**，不碰 flash；最坏情况拔电池/关电源即恢复；
6. 预算/`HOLD` 到时会自动 release（`hook_swap` 顶部），所以即使菜单逻辑卡住，只要 `hook_swap` 还被调用，
   静音窗口就是**有界**的（不超过 `FRAMES`/`HOLD`）。
7. 上一次若真的没恢复（fault/断电），补丁会留在 RAM：`install()` 见到站点已经是我们的补丁字会**认作已装**
   （幂等），这一次退出时照样能写回原字——这是一条自愈路径；`MUTEKEY=0` 的飞行不会写它，
   但**关电源/拔电池会重载 program 段**，补丁自然消失。

**残余风险**：如果载荷在 `hook_swap` 里 fault（不返回），静音会一直留到断电——但那时屏幕也冻了，
用户本来就要断电。**风险：中，可接受，必须在卡包说明里写「异常就断电」。**

### 5.8 对我们自己的解码

不受影响（§7 详述）。对方真机 `keys=63/85` 是活证据：静音期间我们自己的解码照样出键。

### 5.9 站点签名与固件版本

- 按键站点三字（入口/邻字/尾部 bl）在我们镜像上全部吻合，且他们真机 `kswinst=1` 证明相机上也是这三个字；
- 但**尾部 `bl 0x0421ACF4` 是 PC 相对字**，按他们自己的 0006 教训，它不该当硬门槛。
  我们的设计：**入口 + 邻字 = 硬门槛；尾部 bl 只读进日志**（`mute_tail=`）。这样固件小改也不会误拒，
  真不匹配时也不会写错。
- 触摸站点 `0x041F8A8A` 是 2 mod 4，阶段 2 必须用半字读 + 只读探针先验（§2.3 的矛盾）。

### 5.10 风险汇总表

| # | 风险 | 触发 | 影响 | 缓解 | 等级 |
|---|---|---|---|---|---|
| R1 | 全静音吞掉 DISP/PLAY/AE/REC | hold 期间按这些键 | 相机不响应，直到退出 | 文档写清「菜单里这些键归 NOVA」；退出即恢复 | 设计边界 |
| R2 | raw-ADC 组合键旁路 | 按住组合键 | 相机仍可能动作 | 避免组合；V6 观察；后续再评估 | 低—中 |
| R3 | 触摸释放态（阶段 2） | 触摸中开/关菜单 | 相机以为手指还按着 | 不 4 字节硬静音；移植 `fw_down`/`touch_hold` | 中（阶段 2） |
| R4 | DISP 安全启动 | 开机按住 DISP | 进不了安全模式 | 只在 `entry()` 装；V9 验证 | 低，未实测 |
| R5 | 录制中 REC 被吞 | 录制中开菜单 | 停不了录制 | 退出菜单再按；卡包说明 | 中（使用） |
| R6 | 退出未恢复 | release 失败/载荷 fault | 相机按键全死 | 4 路径 release、回读、60 ms 等待、RAM-only、断电 | 中 |
| R7 | 恢复瞬间发布残留键 | 用户按着键退出 | 相机动作一次 | quiet 等待（mask+record 三字全 0）再恢复 | 低 |
| R8 | 固件不匹配 | 换固件版本 | 不静音（fail-closed） | **入口+邻字**硬校验；尾部 bl 只记不判 | 低 |
| R9 | 触摸未对齐访问（阶段 2） | `p_peek32(0x041F8A8A)` | fault 或读错 | 半字读；只读探针先验 | C |

---

## 6. 我们的最小实现方案（`MUTEKEY=0/1`，默认 0）

### 6.1 配置

- 文件：卡上 `a:\NOVAHOLD.CFG`（`navanav.c:155`），与现有 `OSDOFF` 同级；
- 键名：**`MUTEKEY`**，取值 **0/1**（可选加 2=只读校验，见 6.3）；
- 默认 **0**：`install()` 不被调用，一个字节都不写（与今天行为一致）；
- **附加守卫**：`MUTEKEY=1` 要求 **`cfg.keyaddr == 0x062191A8`**（这个站点属于同一个按键模块；换成别的
  KEYADDR 时静音就没有意义，也读不到 quiet 需要的 mask/record）。不满足时记 `mute_st=0x47`（新码）并
  **不安装**——读不到键还静音 = 用户彻底没键可用。

### 6.2 新文件与接口

新增 `port/gx9/navv4/mutekey.c` / `mutekey.h`（形状照抄 `osd_off.c`，不引 libc、不分配、不除零）：

```c
u32  mutekey_install(u32 mode);   /* 0 = 成功；0x41..0x47 = 失败码 */
void mutekey_release(void);       /* 只在站点仍持有我们的补丁字时恢复 */
u32  mutekey_installed(void);
u32  mutekey_status(void);
u32  mutekey_quiet(void);
u32  mutekey_mask(void);          /* 释放时 0x062191A8，只读 */
u32  mutekey_latch(void);         /* 释放时 0x05ECAC8C，只读 */
u32  mutekey_tail(void);          /* 0x041B4F16 的值，只读诊断 */
```

常数（全部来自 `verify_sites.py` 复核）：

```c
#define MK_SITE    0x041B4EE4u
#define MK_ORIG    0xB085B530u   /* 30 b5 85 b0 */
#define MK_SIG2    0x24004605u   /* 05 46 00 24 */
#define MK_PATCH   0x47702001u   /* 01 20 70 47 = movs r0,#1; bx lr */
#define MK_TAIL    0x041B4F16u   /* 诊断用，不参与判定 */
#define MK_MASK    0x062191A8u   /* 只读 */
#define MK_REC     0x062191F8u   /* 只读 */
#define MK_LATCH   0x05ECAC8Cu   /* 只读 */
```

### 6.3 安装流程（fail-closed）

```c
u32 mutekey_install(u32 mode)
{
    u32 i;
    g.st = 0; g.inst = 0; g.q = 0; g.mask = g.latch = g.tail = 0;
    if (!mode) return 0;                       /* MUTEKEY=0：一个字节都不写 */
    if (!in_window(MK_SITE) || (MK_SITE & 3u)) return 0x41;
    if (p_peek32(MK_SITE) == MK_PATCH) {       /* 上一次没恢复：认作已装，release() 会写回原字 */
        g.inst = 1; return 0;
    }
    if (p_peek32(MK_SITE) != MK_ORIG)          return 0x41;   /* 入口 */
    if (p_peek32(MK_SITE + 4u) != MK_SIG2)     return 0x41;   /* 邻字 */
    g.tail = p_peek32(MK_TAIL);                /* 只记，不判 */
    for (i = 0; i < 2u; i++) {
        p_poke32(MK_SITE, MK_PATCH);
        dcache_clean((void *)MK_SITE, 4u);
        icache_invalidate_all();
        if (p_peek32(MK_SITE) == MK_PATCH) { g.inst = 1; return 0; }
    }
    p_poke32(MK_SITE, MK_ORIG);                /* 绝不留在半补丁状态 */
    dcache_clean((void *)MK_SITE, 4u);
    icache_invalidate_all();
    g.st = 0x42;
    return 0x42;
}
```

> 可选 `mode=2`：只做前 5 行校验 + 记 `g.tail`，**不写**。这是「先做只读探针」的正规化，
> 建议保留——首飞前先用它确认相机上的字，再开 1。

### 6.4 释放流程（先等安静，再恢复）

```c
static u32 quiet(void)
{
    if (p_peek32(MK_MASK) != 0u) return 0u;
    if (p_peek32(MK_REC + 0x04u)) return 0u;
    if (p_peek32(MK_REC + 0x08u)) return 0u;
    if (p_peek32(MK_REC + 0x0Cu)) return 0u;
    return 1u;
}

void mutekey_release(void)
{
    u32 i;
    if (!g.inst) return;
    for (i = 0; i < 30u; i++) {                 /* 30 x 2 ms = 最多 60 ms，补丁仍在 */
        if (quiet()) { g.q = 1; break; }
        dly_tsk(2u);
    }
    g.mask  = p_peek32(MK_MASK);
    g.latch = p_peek32(MK_LATCH);
    if (p_peek32(MK_SITE) == MK_PATCH) {        /* 只恢复我们自己的补丁 */
        for (i = 0; i < 2u; i++) {
            p_poke32(MK_SITE, MK_ORIG);
            dcache_clean((void *)MK_SITE, 4u);
            icache_invalidate_all();
            if (p_peek32(MK_SITE) == MK_ORIG) break;
        }
        if (p_peek32(MK_SITE) != MK_ORIG) g.st = 0x45;
    }
    g.inst = 0;
}
```

**释放顺序**（与对方一致，理由见 §5.7）：`mutekey_release()` → `osd_off_disarm(1)` → `unhook()` → `log_final()`。

### 6.5 接线点（我们当前代码的行号）

| 位置 | 现在 | 改成 |
|---|---|---|
| `navanav.c:1279` 附近 `cfg_default()` | `cfg.osdoff = 0u;` | 紧跟 `cfg.mutekey = 0u;` |
| `navanav.c:1354` 附近 `cfg_parse()` | `OSDOFF` 分支之后 | 加 `MUTEKEY` 分支（0..2，默认 0） |
| `navanav.c:1491-1496` `entry()` OSDOFF 安装块之后 | — | `st.mute_req=cfg.mutekey; if (cfg.mutekey) { if (cfg.keyaddr != 0x062191A8u) st.mute_st=0x47; else { st.mute_st=mutekey_install(cfg.mutekey); st.mute_inst=mutekey_installed(); } }` |
| `navanav.c:873-879` `hook_swap()` 预算退出 | `osd_off_disarm(1);` | 前面插 `mutekey_release();` |
| `navanav.c:892-898` BACK 退出 | 同上 | 同上 |
| `navanav.c:1500-1510` `entry()` 重读失败 | 同上 | 同上 |
| `navanav.c:1515-1525` `entry()` 绘制前失败 | 同上 | 同上 |
| `navanav.c:1163-1172` `log_emit()` OSDOFF 字段之后 | — | `mute_req= mute_inst= mute_st= mute_q= mute_mask=0x… mute_latch=0x… mute_tail=0x…` |

`hstate` 加 `u32 mute_req, mute_inst, mute_st;`（`quiet/mask/latch/tail` 从模块 accessor 取）。

### 6.6 日志字段（新增）

| 字段 | 期望 | 说明 |
|---|---|---|
| `mute_req` | 0/1/2 | CFG |
| `mute_inst` | 1 | 实际装上 |
| `mute_st` | 0 | 0=ok；0x41/0x42/0x45 同上；0x47=KEYADDR 无效或不等于 0x062191A8，拒绝静音 |
| `mute_q` | 1 | 释放前看到 quiet |
| `mute_mask` | 0 | 释放时 mask |
| `mute_latch` | 0 | 释放时 busy latch（成功臂清 0 的证据） |
| `mute_tail` | 0xFEEDF065 | 尾部 bl 字（只诊断） |

### 6.7 明确不做的事

- **不写 `0x062191A8`**（mask，自伤）；
- **不写 `key+0x50` / `key+0xA4` / 0x54 字节记录**；
- **不 hook `0x041B5BF4` / `0x03F793C6`**（按键任务/主循环）——只改发布者入口；
- **不碰 raw-ADC**（`0x0621933C`/`0x041B5DCE..`）；
- **不做 trampoline**（GX9 载荷距 program ~58 MB，B.W 够不到；原地 4 字节最省）；
- **阶段 1 不做触摸**（`0x041F8A8A`）。

### 6.8 与 OSDOFF 的关系

正交：`OSDOFF=1` 管「相机 OSD 平面（AF 网格/箭头）」的显示；`MUTEKEY=1` 管「相机输入」。
两者都开时，恢复顺序是 **先按键、后 OSD**——对方也是这个顺序（`keyswallow_release()` 在 `osd_off_disarm(1)` 之前）。

---

## 7. 离线测试：怎么证明它不改变我们自己的按键解码

### 7.1 为什么「我们先读 → 再静音」在结构上就成立

我们每帧读的是 **mask `0x062191A8`**，它由 `key_scan` 在**每个 tick 开头**重算写入（`0x041B59F0`）；
补丁砍的是**下游**的发布者 `0x041B4EE4`（`key_scan` 的调用点 `0x041B5C12` 在 `0x041B5CA0` **之前**）。
两条路径**不共享数据**：

```
key_scan (写 mask) ──► 0x062191A8 ──► 我们的 nav_key（每帧一次读）
        │
        └──► 按键任务 ──► 0x041B4EE4（被补丁短路）──► msg 0xE8001 ──► 相机 app
```

所以：

- **静音不会让我们读到 0**——这正是「写 mask」与「砍发布者」的本质区别；
- **时序上也不需要「先读再写」**：mask 由 `key_scan` 独立维护，我们什么时候读都能读到真值；
- **唯一需要顺序的是退出**：先停读/等安静，再恢复（§6.4/§5.7），避免恢复瞬间把「还按着的键」送给相机。

对方真机 `keys=63`（12 页 SW3）与 `keys=85`（trim）就是这条的**活证据**：相机被静音，我们的解码照常出键。

### 7.2 测试清单

| # | 测试 | 断言 | 现状 |
|---|---|---|---|
| **T1** | `verify_sites.py`：站点字/调用者/唯一性/载荷 0 引用 | 22/22 | ✅ 已跑 |
| **T2** | `patch_semantics.py`：unicorn 跑补丁 | U1 返回 1/2 条指令/不写内存；U2 原字不早退；U3 成功臂清 `[mgr]`+latch；U4 返回 0 进回滚臂；U5 只改 4 字节 | ✅ ALL PASS |
| **T3** | 构建 gate | `MUTEKEY=0`：`mutekey_install` 不被调用（static 断言 + 运行时 0 写）；`MUTEKEY=1`：只多 4 字节代码写 | ⏳ 实现后 |
| **T4** | 解码不变（静态 + host） | 载荷对 `0x041B4EE4`/`0x062191A8` 0 引用；`nav_key` 对同一 mask 序列输出与 mute 开关无关；`port/gx9/novanav/test_novanav_keys.py` 的 K9「0 写 KEYADDR」仍过 | ⏳ 实现后 |
| **T5** | 真机字确认（只读） | `MUTEKEY=2`：`mute_tail=0xFEEDF065`、入口/邻字吻合，一个字节不写 | ⏳ 首飞前可选 |
| **T6** | 现有门禁 | `check_navv4` / `test_navv4_*` 全绿；无未定义符号；载荷尺寸/哈希记录 | ⏳ 实现后 |

> **注意**：`MUTEKEY` 字符串会进 `cfg_parse`，所以 **BIN 哈希一定会变**。
> 不能像 `SWALLOW=0` 那样宣称「逐字节不变」。正确的 gate 是**行为 gate**：
> `MUTEKEY=0` 时 `install()` 不被调用、对 `0x041B4EE4` **0 次写**（K9 同类断言）。

### 7.3 已跑结果的原文（可复查）

- `out/swallow-study/verify_sites.out`：`22/22 checks passed`；
- `out/swallow-study/patch_semantics.out`：`ALL PASS`（U1–U5，含「返回 1 → 成功臂 / 返回 0 → 回滚臂」）；
- `out/swallow-study/fps_recompute.out`：14 份我们的 + 3 份他们的，`6.19 → 19.62 → 23.37`。

---

## 8. 真机一次飞行怎么设计（A/B）

### 8.1 前置

1. 卡包 A：`MUTEKEY=0`（今天的行为），`HOLD=60000`，`KEYADDR=0x062191A8`，键掩码与今天一致；
2. 卡包 B：同一张卡，只把 CFG 改成 `MUTEKEY=1`；
3. 可选：卡包 P：`MUTEKEY=2`（只读校验）——先确认相机上的站点字，一个字节不写；
4. 电池满电；相机静止、同一光照；先拍一张基准照片确认相机正常。

### 8.2 同一段 60 s 脚本（A/B 必须一模一样）

| 时间 | 动作 |
|---|---|
| 0–10 s | 不按键（量 idle） |
| 10–20 s | ↓ 5 次，1 Hz |
| 20–30 s | ↑ 5 次，1 Hz |
| 30–40 s | SET 3 次 + BACK 2 次 |
| 40–50 s | 翻页 ←/→ 各 2 次（若配置了 KEY_PREV/NEXT） |
| 50–60 s | 不按键，等 HOLD 到点自动退出 |

### 8.3 判据

| 项 | A（MUTEKEY=0） | B（MUTEKEY=1） | 判定 |
|---|---|---|---|
| `frames/held_ms` | 复现 1.66–11.85 | **≥ 20 fps** | B 达标 = 静音治好了停帧 |
| `keys=` | ~20 | 与 A 同量级（±20%） | 证明我们自己的解码没坏 |
| `pagesw=`/`edits=` | 与动作匹配 | 与 A 接近 | 证明菜单逻辑没坏 |
| `mute_st` / `mute_q` / `mute_latch` | — | **0 / 1 / 0** | 安装/恢复干净 |
| 相机反应 | 方向键会改驱动模式/自拍 | **无反应** | 证明相机真的收不到 |
| 退出后按键 | 正常 | **正常**（↑↓ 立刻有相机动作） | 证明恢复 |
| 电源拨杆 | 正常 | **正常** | 兜底 |

### 8.4 回退

- 任何异常：卡上 CFG 改回 `MUTEKEY=0`（或删掉这一行），重新插卡；
- 相机无响应：**关电源/拔电池**（补丁只在 RAM，断电即复原）；
- 若 B 的 `mute_st=0x41/0x42`：没装上，什么都没改，按 A 组的结论走。

### 8.5 如果 B 的帧率没回升

那就说明停帧还有一条**不经过发布者**的路径。下一步不是加大静音，而是：

1. 只读探针 `0x03F7901E` / `0x041B5DCE..`（raw-ADC 组合谓词）在菜单期间是否被调用；
2. 在 `0x041B5C9C`（发布前）与 `0x041B4F16`（`msg_snd`）两个点做**计数**（不 hook 入口，只读/计数），
   看静音后相机 app 的交换周期是否仍然抖动；
3. 回到 `latency-2026-12-08.md` §5.1 的「呼吸帧」候选（每 N 个交换真放行一次）。

---

## 9. 结论与建议

**建议：做，但按下面的顺序做。**

1. **阶段 1（现在）**：`MUTEKEY=0/1`，默认 0，只做按键站点 `0x041B4EE4`；
   实现 `mutekey.c/h`，4 条退出路径先 release；**两字硬校验**（入口+邻字），尾部 bl 只记不判；
   写后回读；恢复前 60 ms quiet 等待；`MUTEKEY=1` 要求 `KEYADDR == 0x062191A8`。
2. **先跑离线门禁**：T1/T2 已过；实现后跑 T3/T4/T6；构建通过再上卡。
3. **一次 A/B 飞行**（§8）：这是唯一能把 B+ 变成 A 的实验。预期 B 组 ≥ 20 fps、
   `mute_st=0/mute_q=1/mute_latch=0`、退出后按键正常。
4. **阶段 2（以后）**：触摸 `0x041F8A8A` 单独评估——先只读探针确认相机上的字与未对齐访问行为，
   再决定是否移植 `fw_down`/`touch_hold`（4 字节 return 0 不解决触摸释放态）。在 H6 复验之前不碰。
5. **不做**：写 mask、写记录、hook 按键任务/主循环、碰 raw-ADC、trampoline。

**收益预期**：交互期帧率 **1.66–11.85 → 20–24 fps**；最坏等待 **~604 ms → ~42–50 ms**
（翻页另加我们自己的 46 ms 重合成）；相机不再因菜单按键改驱动模式/自拍/AF 选区。
**代价**：hold 期间相机收不到任何矩阵键（DISP/PLAY/AE/REC 也是），退出即恢复；组合键旁路仍在。
**风险**：可控——RAM-only、默认关、fail-closed、写后回读、恢复有界、断电即复原。

---

## 10. 未证实清单（明确写出来）

| # | 项 | 状态 | 影响 |
|---|---|---|---|
| U1 | 相机 app 内**具体**停帧位置（哪条消息/哪个状态机） | **C**：只有计数级因果，没有指令级 trace | 不影响「静音有效」的判断，但影响后续优化 |
| U2 | 全静音对 **DISP 安全启动** 的影响 | **C**：静态推理低风险，未实测（对方 V9 未跑） | 阶段 1 首飞加一条观察 |
| U3 | **电源键**语义 | **C**：机械/PMIC 路径，不在键码表；未实测 | 低 |
| U4 | **录制中** REC 被吞 | **B**：静态确定，未实测 | 使用边界 |
| U5 | raw-ADC 组合键在菜单期间是否真的触发 | **C**：对方 V6 未跑 | 低—中 |
| U6 | 触摸修好后 **AF 框**是否真的不再出现 | **C**：README 声明 vs `PROGRESS` H6 待复验；无专门日志字段 | 阶段 2 的前置 |
| U7 | `0x041F8A8A` 未对齐访问在 GX9 核心上的行为 | **C**：对方文档自相矛盾（说会 fault，却读成功了） | 只影响阶段 2 |
| U8 | 我们的相机是否与 `03_program.bin` 完全同源 | **B+**：他们真机 `kswinst=1` 已证明按键站点三字一致；我们的 BIN 同源 | 首飞用 `mute_st/mute_tail` 再确认 |

---

## 11. 证据索引

| # | 事实 | 位置 | 等级 |
|---|---|---|---|
| E1 | 0002 patch 头：`keyswallow: minimal in-place mute of the key publisher 0x041B4EE4 and the touch event constructor 0x041F8A8A; CFG SWALLOW=0..3, default 0` | 对方 `patches/gx9-nova-menu/0002-…patch`（sha256 `1d9132b2…`） | A′ |
| E2 | 按键补丁字 `0x47702001` / 原字 `0xB085B530` / 邻字 `0x24004605` / 尾部 `0xFEEDF065` | `keyswallow.h`（0002 新增） | A（我们复核） |
| E3 | 触摸补丁字 `0x47702000` / 原字 `0x4FF7E92D` / 邻字 `0x46162500` / 身份字 `0x0102EBA9` | 同上 + 0006 | A |
| E4 | 调用者 `{0x041B5CA0, 0x041B60E8}`、`{0x041F8E54}`、`{0x041B5C96}` | 我们镜像严格 BL 扫描（`verify_sites.py` K4） | A |
| E5 | `0x000E8001` 全镜像唯一，字面量 `0x041B51E8`，`0x041B4F02` 装载 | `verify_sites.py` K3 | A |
| E6 | 成功臂 `strb r5,[r4]; str r5,[r4,#0x2c]`，latch = `0x05ECAC8C` | `verify_sites.py` K5 + `patch_semantics.py` U3 | A |
| E7 | 返回 0 走回滚臂 `0x041B5CAE`（memcpy `key+0xA4`→`key+0x50`） | 反汇编 + `patch_semantics.py` U4 | A |
| E8 | SW0 6.19 fps / SW3 19.62 / trim 23.37 | 三份 `NOVAHOLD.LOG`，`fps_recompute.py` | A′（原始计数） |
| E9 | `kswinst=1 kswst=0x43 kswq=1 kswl=0`（首飞，触摸失败→AF 框仍被唤起） | `NAVV5-12pages-SW3` + commit `c134f2f` 消息 | A′ |
| E10 | `kswinst=3 kswst=0`（trim，两站点成功） | `NAVV5-trim-SW3-kw3` + `PROGRESS.md` | A′ |
| E11 | 触摸 0x43 是签名设计缺陷，0006 改用「入口+邻字+身份字扫描」 | `0006-…patch`（sha256 `17893771…`） | A′ |
| E12 | 全静音边界（DISP/PLAY/AE 也到不了相机）、raw-ADC 旁路、V1–V10 验收表 | `out-subagent-A-keyswallow.md` §2/§5 | B′ |
| E13 | 我们旧结论：mask 非消费面、写 0 无效、唯一写点建议 | `reports/keyswallow-2026-12-08.md` §0/§5/§8 | A |
| E14 | 我们 14 份日志 23.77 ± 0.24 / 11.85 / 6.42 / 3.49 / 1.66 | `reports/latency-2026-12-08.md` + `fps_recompute.py` | A |
| E15 | 我们载荷对两个站点 0 引用；`KEYADDR` 读点唯一 | `verify_sites.py` K6 + `navanav.c:885-890` | A |

逐条可复跑：`out/swallow-study/verify_sites.py`、`patch_semantics.py`、`fps_recompute.py`；
抓取副本与 sha256 见 `out/swallow-study/upstream/`。
