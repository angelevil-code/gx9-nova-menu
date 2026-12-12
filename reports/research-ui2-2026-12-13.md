# 相机菜单四件难事 + 生态增量：别人怎么做，我们能抄什么

> 生成：**2026-12-12 夜**（文件名按任务指定为 `2026-12-13`；本机 `Asia/Shanghai`，采集截止 **2026-12-12T14:50Z ≈ 北京 22:50**）
> 范围：①按键“一次按下 = 一个事件” ②菜单第一帧的相机 OSD ③菜单持有上限 ④上游胶卷货架翻页
> 证据分级：**A** = 本轮直接读到的源码/API/页面原文（给出行号或 JSON 字段）；**B** = 由 A 直接推出（写明算式）；
> **C** = 单方自述、相对时间或未验证假设（明确标注）。
> 方法：GitHub REST + `raw.githubusercontent.com`（本轮可用）+ 本机上游快照 `nova-work/gx9-nova/GX9-nova-main`
> （对应 `frxncyyy/nova`）+ 我方 `port/gx9/navv41/` 与我方报告。抓取物全部在 `out/research-ui2/raw/`，
> 清单与 sha256 见 `out/research-ui2/README.md`。
> 纪律：**只新建本报告 + `out/research-ui2/`**；未改代码、`_todo.json`、`CURRENT.md`、卡包。拿不到的一律进 §6，不补不猜。
> **并发提醒**：写本报告期间 `port/gx9/navv41/navanav.c` 被并行修改（mtime 22:48，HOLD 策略已变）。本文所有 navv41 行号以
> **2026-12-12T14:52Z 读取**为准；引用前请重新 `grep`，不要拿本报告的行号当契约。

---

## 0. 一页纸（先看这张）

| 问题 | 别人的答案（带数值） | 我们该怎么做 |
|---|---|---|
| **1 按键单击丢** | **没有一家靠“每帧读一次键字”**。NOVA 上游把固件自己的键扫描入口 `KEY_SITE` 改成 `bl key_tramp`，**每次扫描**做 `pressed = raw & ~prev_raw`，压进 **32 深**队列；CHDK 自己的键盘任务 `_SleepTask(10)` **10 ms 轮询**；Luminol 直接挂固件 **4 个按键分发器**，读包里的 `trig/rep/rel` 三个边沿字，回调返回 `CONSUME` 就**只清匹配位、其余放行**；ML 是**阻塞事件队列**（`msg_queue_receive(...,0)`），`handle_buttons` 返回 0 就把事件吞掉。 | **抄 NOVA 的结构，不抄它的地址**：把键钩子挂在 GX9 的扫描站点 **`0x041B5C12`**（**FuchaZ 已实现**；我们 navv41 尚未合入），每次扫描更新 `prev` + 把 press 边沿压进 **32 深环形队列**；菜单任务每帧只消费队列。**采样 5–10 ms（100–200 Hz）**，**不加软件去抖**（固件已去抖；最多 2/3 多数 = 20 ms）。我们现有的 **5 ms 采样器**够快，坏在“**单布尔 latch、没有队列**”和“任务没被调度”。 |
| **2 菜单第一帧看到对焦框** | NOVA 上游的代码里**没有“第 4 块 OSD 平面”的字段**（GX80）：它只把 **A/B/C 三层 `v[4..6]=0`**，保住 UI 层 `v[7]`，并在 **`disp_own()` 里、第一次画之前同步 `vis_reapply_all()`**。字段 `v[8]` 上游**只读不写**（注释是“UI plane on output 1 alternate”），`v[9]/v[10]` 完全不碰。novax9 在 limitations 页**公开承认没解决**：“native AF overlay sits on a display layer that NOVAX9 does not yet suppress”。 | **“先 commit 一次 + 常驻关闭”两件事都要**：菜单**首次合成之前**必须同步跑一次 `v[8]=0` 的 replay（不是等看门狗）；此后在每次 visibility pass 里都清 `v[8]`（常驻）。**我们现在的顺序错了**：`away_try_menu()` 先合成、再把 `osdpending` 交给 10 ms 看门狗 → 第一帧就会带 OSD。改**两段式开菜单**：latch → hide（replay）→ compose。 |
| **3 菜单持有上限** | **别人没有 60 s 上限**。NOVA 上游只有“任务死掉”的看门狗：`++S.heartbeat > 150`（**≈1.5 s**）才关菜单并交还屏幕；CHDK 的 ALT 模式、ML 的菜单都是“再按一次才退”。 | **`HOLD=0`（不限时）**或把 `HOLDMAX` 放到 30 min；保留 **1.5 s 心跳看门狗**。**注**：写报告期间 navv41 工作树已把“AWAY 飞行无预算 + HOLDMAX 默认 30 min”改进去（替代 60 s 硬顶），落地前以工作树为准（§3）。 |
| **4 胶卷翻页** | NOVA 上游**不是整页翻**：一屏 **5 支**（中心 ±2；d=±3 的预取落在 720 宽外），**5 个可点区**（`zx={0,140,300,420,580,720}`）；**←/→ 单步 ±1**、**转盘 = →**、**↑/↓ 切货架组**、PLAY/AFAE 进详情、MENU 装载；长按 **40 次扫描（≈400 ms）后每 9 次（≈90 ms）** 连发；到头是**回弹 nudge，不循环**。 | 864×480 上保持 **5 支 / 5 个可点区**（中心 ±2；`zx` 等比放大到 0,168,360,504,696,864），保留 1D 弹簧滚动 + 底部圆点；←/→ 单步、↑/↓ 切组、转盘单步、长按 400/90 ms；不要做“整页翻页”。 |
| **5 生态（12:22Z 后）** | novax9 **只有站点/文档/重构 5 个 commit**（12:59–13:50Z），**#7 无新回复、无修复**；#5 有 2 条新实测（13:30/13:38Z）。FuchaZ **0 commit**（`pushed_at=08:00:39Z`）；上游 NOVA **0 commit**（`pushed_at=12-02`）；**没有新的 GX9 固件/LUT/菜单注入项目**。 | 可借鉴：novax9 在 limitations 页把“**原生叠层未压制**”写成公开已知问题（口径可抄）；#5 的 `D=1280 720` 在屏取数法可抄。需规避：把站点/文档提交当“修了 #7”。 |

---

## 1. 按键：怎么保证“一次按下 = 一个事件”

### 1.1 先纠正一个前提：相机固件并不读 `0x062191A8`

我们自己的 A 级结论（`reports/keyswallow-2026-12-08.md` §0）已经写明：

- `0x062191A8` 是**按键任务内部的去抖锁存字**，全镜像**只有一个静态读者**——按键任务体 `0x041B5BF4` 自己（读点在 `0x041B5C58/0x041B5C7C`，只做 bit0/bit1 读改写）；
- **相机自己的按键消费面不读这个字**：它读 `key+0x50` 的 **0x54 字节按键记录**（`0x041B4EE4` 把它 memcpy 进消息发走），外加直接读 raw ADC 的谓词；
- 因此“每帧把 `0x062191A8` 写 0”既挡不住相机，还会让我们自己看到假 release（一次按键触发两次）。

**结论**：所谓“固件 UI 抢键”，准确说是“**相机和我们消费同一批按键事件，谁先清位谁算数**”。要抢回来，必须在**消费者侧**动手：要么挂在**固件键扫描入口**（NOVA/FuchaZ），要么挂在**按键记录写入点**（我们的 keyfilter / Luminol 的 packet 清位）。写锁存字是死路。

- 我方证据：[`reports/keyswallow-2026-12-08.md`](reports/keyswallow-2026-12-08.md)、[`reports/key-input-gx9.md`](reports/key-input-gx9.md)
- 公开代码里同样的判断：NOVA 上游在 `key_after()` 末尾直接 `ks[0]=ks[1]=0` 并注释 “the camera sees no buttons while the menu is open”（A）
  <https://github.com/frncyyy/nova/blob/main/developer/src/fw.c#L213-L214>

### 1.2 五家外部做法 + 我们（全部 A 级源码）

| 项目 | 挂在哪 | 采样/触发 | 边沿与去抖 | 队列 | 怎么“吃掉”相机的键 | 连发/长按 |
|---|---|---|---|---|---|---|
| **NOVA 上游**（GX80 v1.2/1.3，`frxncyyy/nova`） | 把固件键扫描调用点 `KEY_SITE=0x1651da` 的 `bl 0x164f82` 改成 `bl key_tramp`；`key_after(u32 *ks)` 每次扫描被调用 | **每次固件扫描**；由 `HOLD_SCANS 55 /* about 0.55 s */` 反推 **≈10 ms/次**（B） | `u32 pressed = raw & ~prev_raw`；**只认 0→1**；`prev_raw = raw` 每扫描无条件更新 | **`#define QN 32`** 的环形队列，`q_push()` 满则丢 | 菜单打开时 `ks[0]=ks[1]=0`；短按组合键先藏键、松手后 **replay 8 次扫描**（≈80 ms）再还给相机 | 方向键按住 **>40 扫描（≈400 ms）** 后，**每 9 扫描（≈90 ms）** 推一次；`hold_scans>=55`（≈550 ms）开菜单 |
| **Luminol**（S5，`LumiMod/Luminol`） | 挂固件 **4 个按键分发器** + 主轮询门：`S5_VA_KEY_DISPATCH_MAIN/REP/ALT/DIAL`、`S5_VA_KEY_POLL_GATE` | **每个固件按键包一次**（不是自己轮询）；UI 心跳任务注释写 **~100 Hz even when idle** | 固件包已带 **held/trig/rep/rel** 四个字；`S5_KEY_EV_PRESS/REPEAT/RELEASE` 直接映射 | 注入队列 **16**（`S5_KEY_REMOTE_QUEUE`） | 回调返回 `S5_KEY_CONSUME`：**只清匹配的边沿位，其余位放行**（`pkt[1/5/9]` 等）；`CONSUME_ALL` 清整个包 | 长按默认 **500 ms**（`S5_KEY_DEFAULT_LONG_PRESS_MS`）；注入时 **hold → rel → 60 ms gap** |
| **CHDK** | 自己的键盘任务 `mykbd_task()` + `_kbd_p1_f` 包装 | **`_SleepTask(10)` → 10 ms 轮询**（明确常量） | 固件物理键状态经 `kbd_process()`；CHDK 不另做去抖 | `action_stack`（脚本动作栈，非按键队列） | `kbd_process()` 返回 1 时用 `kbd_mod_state` **覆写 `physw_status[2]`**，相机看不到；返回 0 则原样放行 | ALT 模式按住/切换；USB remote 可注入 |
| **Magic Lantern** | 覆盖 `GuiMainTask`（`TASK_OVERRIDE(gui_main_task, ml_gui_main_task)`） | **事件驱动、阻塞等待**：`msg_queue_receive(gui_main_struct.msg_queue,&event,0)` | 由 Canon 的 GUI 事件队列产生；ML 不轮询 | Canon 的消息队列本身 | `handle_buttons(event)` **返回 0** → `continue`，事件不再传给 Canon 处理函数 | 由 feature 自己按 `event->param` 判定长按/组合 |
| **novax9** | **不挂任何东西**（#7 报告者原话 “the card runtime hooks nothing itself”） | — | — | — | — | — |
| **我们（navv41）** | ①`KEYPOLL` 快采样任务读 `KEYADDR`；②看门狗 10 ms 兜底；③keyfilter 挂**记录写入点 `0x041B4F6C`**；④（FuchaZ 线）常驻 keyhook 挂 **`0x041B5C12`** | 任务 **5 ms**（`AWAY_KP_MS 5u`，200 Hz）+ 看门狗 **10 ms** | 只认 0→1；但 `st.away_kp_press` 是**单布尔 latch**，不是位图/队列；`away_kp_note()` 还有“`away_lvl` 已高就不再 latch”的条件 | **无队列**（1 个 latch） | keyfilter 在记录层**只清组 A**，组 B/C/D 放行 | 连发只在 EDIT 模式；菜单路径无 400/90 ms 连发 |

**URL**（按行）：

- NOVA `fw.c`：`QN 32` [#L187](https://github.com/frxncyyy/nova/blob/main/developer/src/fw.c#L187)、`HOLD_SCANS 55` [#L196](https://github.com/frxncyyy/nova/blob/main/developer/src/fw.c#L196)、`key_after` 边沿/队列/清零/连发 [#L197-L245](https://github.com/frxncyyy/nova/blob/main/developer/src/fw.c#L197-L245)
- Luminol `s5_key_abi.h`：CONSUME 语义 [#L30-L31](https://github.com/LumiMod/Luminol/blob/main/sdk/include/s5_key_abi.h#L30-L31)、4 个分发器 [#L55-L60](https://github.com/LumiMod/Luminol/blob/main/sdk/include/s5_key_abi.h#L33-L40)、注入队列/gap [#L397-L412](https://github.com/LumiMod/Luminol/blob/main/sdk/include/s5_key_abi.h#L397-L412)
- Luminol `s5_key.c`：`s5_key_dispatch_pkt()` [#L634](https://github.com/LumiMod/Luminol/blob/main/sdk/src/s5_key.c#L634)、`key_clear_pkt_desc()` 按 trig/rep/rel 清位 [#L522-L570](https://github.com/LumiMod/Luminol/blob/main/sdk/src/s5_key.c#L517-L570)
- Luminol `s5_ui_mgr.c`：`uiTSK ... ~100 Hz even when idle` [#L33](https://github.com/LumiMod/Luminol/blob/main/sdk/src/s5_ui_mgr.c#L33)、心跳入口 [#L2351-L2357](https://github.com/LumiMod/Luminol/blob/main/sdk/src/s5_ui_mgr.c#L2351-L2357)
- CHDK 镜像 `platform/generic/kbd.c`：`_SleepTask(10)` 轮询 [#L72-L80](https://github.com/pelrun/CHDK/blob/master/platform/generic/kbd.c#L72-L80)、`my_kbd_read_keys()` 覆写 `physw_status` [#L132-L160](https://github.com/pelrun/CHDK/blob/master/platform/generic/kbd.c#L132-L160)
- ML 镜像 `src/gui.c`：阻塞 `msg_queue_receive(...,0)` + `handle_buttons` 返回 0 吞事件 [#L60-L135](https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/gui.c#L100-L180)
- novax9 #7 报告者原话：[#issuecomment-7651081948](https://github.com/hoangphi01/novax9/issues/7#issuecomment-7651081948)

### 1.3 数值复算（B）

```
NOVA 扫描周期 = 0.55 s / 55 = 10 ms                 → 100 Hz
首次连发延迟 = 40 × 10 ms = 400 ms
连发间隔     = 9  × 10 ms = 90 ms
组合键 replay = 8  × 10 ms = 80 ms
任务死亡判定 = 150 × 10 ms = 1.5 s
Luminol 长按 = 500 ms（常量直给）；注入 gap = 60 ms
CHDK 轮询   = 10 ms（常量直给）
我们快采样   = 5 ms（200 Hz）；看门狗 = 10 ms
FuchaZ 实机：kh_n/keyreads = 3016/328 = 9.19 次扫描/帧交换（B；证明扫描远快于一帧一次）
```

FuchaZ 的数字来自他的公开日志（`keys=23 keyreads=328 kh_n=3016 kfcleared=73`，同一趟）：
<https://github.com/FuchaZ/gx9-firmware-lab/blob/main/PROGRESS.md>（§66，本机快照 `out/research-ui2/raw/fuchaz_PROGRESS.md`）。

CHDK 的 10 ms 还有一个**重要坑**（C，但来自 CHDK 开发者论坛原话）：LCD 开着时“读键盘”间隔**不是**精确 10 ms，会抖；只有关屏时才精确 10 ms。
<https://chdk.setepontos.com/d/48-implementing-an-additional-high-priority-thread-for-monitoring-serial-data/24#1>

### 1.4 为什么我们现在会“单击丢、要连按好几次”

按代码逐条对（`port/gx9/navv41/navanav.c`）：

1. **采样任务可能根本没跑**：`awaypoll=0 awayktlive=0` 是 12-12 真机复现过的签名（`CURRENT.md` 失败项）。任务建了不等于被调度；5 ms 再快也没用。
2. **只有一个布尔 latch，没有队列**：`st.away_kp_press = 1u`（[`navanav.c:2733`](port/gx9/navv41/navanav.c)），`hook_swap()` 每帧 `away_kp_take()` 一次。同一帧内两次按下会被合并成一次；菜单忙一帧就丢一次。
3. **latch 条件会让“下一次按”看不见**：`if (!st.away_kp_lvl && (!st.away_lvl || ...))`——如果上一次 release 没被识别、检测器 level 还高，下一次 press 不产生 latch。navv38 报告里“Fn2 唤不回”就是这个型（`reports/navv38-2026-12-12.md` §3.2）。
4. **菜单只在“被抑制的 exchange”里消费**：交换率 ~25–40 ms/次；按键是异步的，短按完全可能落在两次 exchange 之间。

对照别人：NOVA **每次扫描**都更新 `prev_raw`（release 永远看得见），press 单独进队列；Luminol 的 `rel` 是固件包里的**独立字**，不靠我们自己推；ML 根本不轮询，事件不会“落在两帧之间”。

### 1.5 给我们的**一条**具体建议

> **把“按键事件”从显示交换路径里彻底拆出来：在固件键扫描站点 `0x041B5C12` 挂常驻 keyhook，每次扫描做 `pressed = raw & ~prev; prev = raw;`，把 `pressed` 压进 32 深环形队列；菜单任务每帧 `pop` 一条，不做“按住下一帧才算”。**

落地参数（可直接写进 CFG/断言）：

| 项 | 值 | 依据 |
|---|---|---|
| 采样点 | GX9 `0x041B5C12`（`bl 0x041B58A6` 的调用点） | 我方 `reports/key-input-gx9.md`；FuchaZ keyhook 同站点，`kh_site_word=0xFE48F7FF` |
| 采样率 | **5–10 ms（100–200 Hz）**；保留我们 5 ms 快任务作冗余 | NOVA 10 ms / CHDK 10 ms / Luminol ~100 Hz；我们 5 ms |
| 去抖 | **不加**（固件已去抖）。若实测抖动，**2/3 多数 = 20–30 ms**，不要更长 | NOVA/CHDK/ML/Luminol 都不做软件去抖；短按 40–60 ms，>30 ms 去抖会吃键 |
| 队列 | **32 深 SPSC 环形**（press 位图，不是布尔） | NOVA `QN 32`；Luminol 注入 16 |
| 边沿 | 只认 0→1；`prev` **每扫描无条件更新**；**绝不合成 release** | NOVA `fw.c:213`；我们 keyswallow 的教训 |
| 消费 | 相机侧在记录写入点 `0x041B4F6C` **只清组 A**（我们已有 keyfilter）；我们侧从队列取 | 我们 keyfilter；Luminol `CONSUME` 同型 |
| 常驻 | `PERSIST=1` 时退出**不拆 keyhook**（否则下次 `reopen=0`） | FuchaZ §64：navv22 无条件 `keyhook_release()` → AF/AE 唤不起；`c810662e` 不拆 → `reopen=1` |
| 连发 | 首次 **400 ms**，之后 **90 ms**；长按阈值 **500–550 ms** | NOVA 40/9 扫描；Luminol 500 ms；NOVA `HOLD_SCANS 55` |
| 观测 | 日志必须有 `kh_n`、`keyreads`、`kh_n/keyreads`、`kfcleared`、`keys` | FuchaZ §66 已有这套 |

**如果只做一件事**：把按键从“每帧读一次 + 单 latch”改成 **keyhook 边沿 → 32 队列 → 菜单每帧 pop**；这一条同时解决“丢单击”和“菜单忙时连按”。

### 1.6 不要做

1. **不要写 `0x062191A8`**：相机不读它，只会骗到我们自己（`reports/keyswallow-2026-12-08.md` §0）。
2. **不要伪造 release**（“下一次读看到 0 就当松开”）：会把一次按键变成两次。
3. **不要整包清 `key+0x50` 记录**：记录里还有状态字，消费端未定位（同上 §4）。
4. **不要把 keyhook 的地址从 GX80 直接搬**：NOVA 的 `0x1651da/0x164f82` 是 GX80；GX9 是 `0x041B5C12/0x041B58A6`。

---

## 2. OSD：菜单第一帧为什么能看到对焦框

### 2.1 NOVA 上游怎么“关 OSD”：代码里没有第 4 块平面的字段

上游 `disp.c` 的 visibility 钩子只做三件事（A）：

```c
u32 disp_vis_hook(u32 *v) {
    if ((policy_active() || state == DISP_RELEASING) && v[0] <= 1) {
        v[4] = 0; v[5] = 0; v[6] = 0;          // A/B/C 三层关
        if (v[0] == 0 && !v[7] && !v[8]) { ... } // UI 层模式未知时补
    }
    return VIS_APPLY(v);
}
```

- 它**保住 `v[7]`（UI 层模式）**，因为那是 NOVA 自己画进去的帧；
- `v[8]` 只出现在“UI 层模式未知”的保护条件里，**从不写**；注释把 `[8]` 定义为 “UI plane on output 1 (alternate)”；
- `v[9]/v[10]` 完全不碰。

上游**什么时候应用**：`disp_own()` 里先冻结交换、等 GUI 任务退出，然后**在第一次画之前** `vis_reapply_all()`；不是等看门狗，也不是每帧重刷（A）。

- `disp.c`：`disp_vis_hook` [#L215-L233](https://github.com/frxncyyy/nova/blob/main/developer/src/disp.c#L213-L233)、`disp_own()` 同步 reapply [#L251-L275](https://github.com/frxncyyy/nova/blob/main/developer/src/disp.c#L255-L285)

**关键差异**：上游把 `OSD0/OSD1` 当作 **UI 帧缓冲**（它自己也画在上面），代码里**没有“第 4 块 OSD 平面”的字段**；如果 GX80 也有，上游并没有关它（B）。**GX9 多了一块独立的 OSD 平面**（`+0x1cc/+0x20c`），叠在 UI 之上——这是我方 `osd-deep` 的结论（B+），也是上游代码不能直接解释 GX9 的原因。

### 2.2 novax9 公开承认“没压制”

limitations 页原文（A）：

> “When you half-press to focus with the film menu open, the camera's own AF frame and green focus-peaking lines draw on top of the NOVAX9 menu. … the native AF overlay sits on a display layer that **NOVAX9 does not yet suppress** while the menu is open. A fix is planned for a future release.”

<https://github.com/hoangphi01/novax9/blob/main/pages/limitations.html>

→ 这是**同一类问题**的公开自述；他们没有 `v[8]` 这类字段级方案。我们在这条线上**比他们靠前**，但也说明“没人能给我们抄现成的 GX9 OSD 关法”。

### 2.3 Luminol 的做法：不“关”，而是“盖”

Luminol 的 `menu_bg` 插件挂官方菜单的 **page compose** 两个 BL 点（`VA_PB1_PAGE_COMPOSE_0/1`），在官方菜单 framebuffer 上做 NEON 混合/贴壁纸，并用 `is_fullscreen_opaque_menu()` 判断“这是不是全屏不透明菜单”（A）。

- 它不关任何 plane，也不改 visibility 记录；它是**在相机画完之后、present 之前改像素**。
- 对我们的启发：如果 `v[8]=0` 真机上被证伪（黑层/无效），退路是**在 OSD 平面合成前清/盖**，而不是回去画我们的帧。
- `plugins/menu_bg.c`：<https://github.com/LumiMod/Luminol/blob/main/plugins/menu_bg.c>（`hook_page_compose_0/1`、`is_fullscreen_opaque_menu`、`blend_official_menu_fb`）

### 2.4 我们现在的实现与**顺序错误**

`port/gx9/navv41/osd_off.c`（A）：

- `OSD_APPLIER 0x0407F9AA`、`OSD_SHADOW 0x05EE5DE4`、`OSD_REG_OSD0 0x1CC`、`OSD_REG_OSD1 0x20C`、`OSD_REG_UI 0x190`、`OSD_REG_UI_SRC 0x120`、`OSD_LOCK_ID 0x13`；
- `v[8]=0` 清 `+0x1cc` bit0；menu 模式 `both` 时**也清 `v[9]`**（`+0x20c`）；
- `osd_off_install_menu()` **只打补丁、抓记录、不 arm**；`osd_off_menu_hide()` 才 `armed=1`，若平面还开着就 `replay(last_v[0])`。

`port/gx9/navv41/navanav.c`（A）：

```c
if (away_try_menu()) {                 // ① 先合成菜单（第一帧已经带 OSD）
    ...
    st.osdwant = 1u;
    st.osdpending = st.osdmenu;        // ② 再交给看门狗
    return nova_suppress(idxp);
}
...
if (st.osdmenu && st.osdpending) {     // ③ 看门狗（10 ms 任务）才 hide
    u32 rc = want ? osd_off_menu_hide() : osd_off_menu_show();
}
```

→ **至少第一帧能看到相机 OSD**，因为 hide 发生在 compose 之后、且要等看门狗任务（10 ms 量级，仍可能已经扫出一帧）。这与用户症状完全一致。

### 2.5 正确答案：**“打开前 commit 一次” + “常驻关闭”**，不是二选一

- **常驻**：只要菜单占着屏，每次 visibility pass 都应把 `v[8]` 清 0（我们已经有 filter，这点对）。
- **打开前 commit 一次**：在**第一次 compose 之前**必须主动 replay 一次最后记录（因为 applier 只在固件 mask 变化时才跑，arm 后不 replay 就永远不生效——`reports/osd-deep-2026-12-08.md` §6.2 已经写明）。
- 上游 `disp_own()` 就是“**先 reapply、再画**”的现成先例（§2.1），证明这个调用可以同步做。

### 2.6 具体改法（两段式开菜单）

```text
swap hook:
  if (tap_edge && !menu_open) {
      menu_want = 1;                  // 只 latch，不 compose
      return suppress;                // 本帧不画
  }

10 ms 任务（或 keyhook 消费路径，非显示回调）:
  if (menu_want && !menu_open) {
      if (osd_off_menu_hide() == OSD_OK) {   // 先关 OSD（lock 0x13 + replay）
          compose_first_menu_frame();         // 再画第一帧
          menu_open = 1; menu_want = 0;
      } else { /* fail-closed：不进菜单，记 osdms/osdfail */ }
  }
```

- 代价：开菜单多 **≤10 ms** 延迟（一个任务 tick），换来第一帧无 OSD。
- 若坚持在 swap 回调里做：把 `osd_off_menu_hide()` 放在 `away_try_menu()` **之前**，但显示回调里拿锁 0x13 有阻塞风险；建议用上面的两段式。
- 退出时保持现在的 `osd_off_menu_show()`（disarm + replay 原记录），不要只写回 4 字节。

### 2.7 字段对照：`osd-deep` 里哪些字段上游“没用”

| 字段 | GX9 含义（`osd-deep`） | 上游 NOVA（GX80）用法 | 我们 navv41 | 结论 |
|---|---|---|---|---|
| `v[4..6]` | A/B/C 颜色叠加层 | **写 0** | 未动（本来 0） | 可抄，但 GX9 网格不在这 |
| `v[7]` | **UI 平面模式（我们的帧）** | 保护，不写 | **绝不碰** | 红线 |
| `v[8]` | **OSD 平面 A 使能（`+0x1cc` bit0）** | **只读**（UI plane alternate 保护） | 菜单模式写 0 | **这就是“它们没用的字段”**；GX9 必须用 |
| `v[9]` | OSD 平面 B 使能（`+0x20c` bit0） | 完全不碰 | `both` 时写 0 | 可选；`osd-deep` 只点名 `v[8]`，`v[9]` 是 navv38 加的（证据弱一档） |
| `v[10]` | 未知 | 不碰 | 不碰 | 保持 |

- `osd-deep` 的方案只要求 `v[8]=0`，并明确“保持 `v[9]` 原值”（`reports/osd-deep-2026-12-08.md` §5/§6.5）；
- navv41 在 menu 模式把 `v[9]` 也清 0，理由是“全平面关函数 `0x04068F02` 也清 `+0x20C` bit0”（`osd_off.c:158-163` 注释，B 级）；
- 真机 A/B 建议：**先只 `v[8]=0`** 看对焦框是否消失、UI 是否正常；再开 `v[9]=0` 看有无额外收益。两次都记 `osdon/osdsw/osdms`。

### 2.8 风险（必须写进飞行单）

`v[8]` 在 GX80 的注释是 “UI plane on output 1 (alternate)”，在 GX9 我们的静态分析里却是 OSD 平面 A 使能——**这是跨型号语义分歧**。离线 unicorn 只能证明“写 `v[8]=0` 后 `+0x1cc` bit0=0、UI 模式/源不变”（`osd-deep` C2/C5），**不能证明硬件上一定不黑层**。所以第一次真机只开 `v[8]`、30 秒观察；画面黑立刻 disarm（`osd_off_disarm(1)` 会 replay 原记录）。

---

## 3. 菜单持有上限：别人挂多久

| 项目 | 有没有自动释放 | 数值/机制 | 证据 |
|---|---|---|---|
| **NOVA 上游** | 只有“任务死亡”看门狗，**没有用户计时** | `++S.heartbeat > 150` → 关菜单、交还屏幕；150×10 ms = **1.5 s** 没心跳才动手 | `fw.c` [#L199-L203](https://github.com/frncyyy/nova/blob/main/developer/src/fw.c#L199-L203)（A） |
| **Luminol** | **没找到菜单 idle 计时器**（B：不排除其它模块） | `s5_ui_mgr.c` + `s5_key.c` 里只有 **toast 到期**（`s_toast_expire_ms`）；菜单靠用户关 | `s5_ui_mgr.c`（A 读到 toast；grep 未见 menu-timeout 符号） |
| **CHDK** | 没有 | `enter_alt()/exit_alt()` 只由键触发；ALT 模式一直挂到再按 | `core/kbd.c`（A） |
| **ML** | 没有 | `ml_gui_main_task` 阻塞等事件；菜单是状态，不是计时器 | `src/gui.c`（A） |
| **novax9** | 没有（但有 freeze 已知问题） | 菜单一直开；#5 是“菜单开 + 半按冻结”，不是超时 | `limitations.html`（A） |
| **我们 navv41**（14:52Z 工作树） | **AWAY 飞行已无预算；直通飞行仍有 15 s** | `DEF_HOLD_MS 15000` 只对 **AWAY=0** 生效（`if (!cfg.away && (frames>... \|\| hold_ms...))`）；AWAY 飞行的退出是显式的（Fn2 长按/Exit/看门狗/UNINSTALL）。`HOLDMAX` 默认 **1800000 ms（30 min）**，`HOLD_CEIL_MS` 24 h 只是解析上界；原来 `MAX_HOLD_MS=60000` 的**硬顶已作为策略删除**（常量还在，用于 settle/wait 解析）。 | `navanav.c` `DEF_HOLD_MS` [#L517](port/gx9/navv41/navanav.c)、`DEF_HOLDMAX_MS`/`HOLD_CEIL_MS` [#L551-L552](port/gx9/navv41/navanav.c)、释放条件 [#L3049-L3050](port/gx9/navv41/navanav.c)、`HOLDMAX` 解析 [#L4434](port/gx9/navv41/navanav.c)（A，14:52Z） |

**给我们的建议**：

1. **默认 `HOLD=0`（不限时）**；如果一定要有上限，用 `HOLDMAX=1800000`（30 min）而不是 60 s。用户抱怨的 60 s 原来就是 `MAX_HOLD_MS` 的硬顶——navv41 工作树已经把这层策略删掉，落地时确认卡包 `NOVAHOLD.CFG` 里 `AWAY=1` 且没有被 512 B 截断（navv41 的 `cfgtrunc=1` 就是为这个加的）。
2. 保留 **1.5 s 心跳看门狗**（照抄 NOVA 的 150 次扫描），只在“我们的任务真的不跑了”时自动退出——这是**故障保护**，不是用户体验。
3. 若产品上一定要限时：用**按键活动刷新**的 idle 计时（每次 `keyev++` 重置 `t0`），不要固定倒计时；并在屏上给 5 s 倒计时提示。
4. 退出理由要分：`hold` / `user_back` / `task_dead`，日志里能区分“用户关的”和“被踢的”。

---

## 4. 胶卷货架：上游 `can.c` 怎么翻、一次几支、键怎么映射

> **先纠正一个前提**：`can.c`（484 行）只是**画筒子的渲染器**（圆柱/钢盖/4bpp 标签/16 色板/地面反射），**没有翻页、没有键位**。货架状态机在 `menu.c`：`shelf_step()`/`shelf_switch()`/`key_shelf()`/`draw_shelf()`/`menu_tick()`。下面给的是 `menu.c` + `can.c` 的实际组合。

### 4.1 布局与数量（A，源码 + 我们逐像素量过）

| 项 | 值 | 出处 |
|---|---|---|
| 舞台地面 | `can_stage(FLOOR_Y=262, 150)` | `menu.c` `draw_shelf()` [#L1187-L1200](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L1188-L1200)；`filmui-research-2026-12-12.md` 量得 262 |
| 一屏可见 | **5 支**（中心 ±2；`draw_canisters()` 只画 \|d\|≤2.7 槽，`pose_of` 在 d=±2 到 46/674 px，d=±3 出 720 右界）。`menu_tick` 的 `d<=3` 预取 7 支只是为滚动平滑，不是可见数 | `menu.c` `draw_canisters()` / `menu_tick()` [#L813](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L813)、[#L1136-L1150](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L1136-L1150) |
| 可点区 | **5 个**：`zx[6]={0,140,300,420,580,720}`；中心区 id=8（装载），两侧各 2 个（单步） | `menu.c` [#L1195-L1196](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L1195-L1196) |
| 间距 | **不等距**：可点区宽 ~140 px；筒心 d=±1 约 192 px、d=±2 约 314 px（`pose_of` 的 192/122 系数），越往外越挤并缩小 | `menu.c` `pose_of()` [#L774-L786](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L774-L786)、`zx` |
| 底部 scrubber | 每支一个圆点；`step = n>40 ? 8 : 12` px；当前点是 14×4 琥珀短线 | `menu.c` `draw_static()` [#L1128-L1136](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L1128-L1136) |
| 最大片数 | `sh_list[160]` | `menu.c` [#L89](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L89) |

### 4.2 “翻页”其实是**连续弹簧滚动**，不是整页翻

- 状态是 `sh_pos`（Q16 定点）追 `sh_target`：`spring_step(&sh_pos, sh_target<<16, dt, 210, 86)`（A，`menu_tick()`）。
- 单步：`shelf_step(d)` 只改 `sh_target += d`；**到头不循环**，而是 `sh_nudge = ±1` 让画面回弹一下（A，`menu.c` [#L480](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L480)）。
- 切组：`shelf_switch(dir)` 切“Kodak/Fuji/…”货架组，记住每组上次位置 `sh_group_at[]`（A，[#L316-L322](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L316-L322)）。
- 触屏拖拽 = 直接改 `sh_pos`，松手按速度甩（`M_SHELF`/`M_SHELFV`）。

### 4.3 方向键映射（A，`key_shelf()`）

| 输入 | 动作 |
|---|---|
| `K_LEFT` | `shelf_step(-1)` |
| `K_RIGHT` / `K_DIAL` | `shelf_step(+1)`（**转盘按右键算**） |
| `K_UP` | `shelf_switch(-1)`（上一组） |
| `K_DOWN` | `shelf_switch(+1)`（下一组） |
| `K_PLAY` / `K_AFAE` | 进详情页（`SC_DETAIL`） |
| `K_MENU` | 装载当前片（再按 = unload） |
| `K_FN2` | 返回 |
| `K_DISP` | 进/出 peek（紧凑预览，`key_peek`） |
| 长按方向键 | 400 ms 后每 90 ms 连发（§1.2，NOVA keyhook） |

出处：`key_shelf()` [#L487-L496](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L488-L496)；`key_peek()` 的 `SC_SHELF` 分支 [#L567](https://github.com/frxncyyy/nova/blob/main/developer/src/menu.c#L567)。

### 4.4 novax9 的对照（C，我们自己的量测）

`reports/filmui-research-2026-12-12.md` §1.1：novax9 是 **6 tab × 单列 9 行**，行距 35 px，**滚动不是整页翻**，右侧 4 px thumb 是唯一进度指示；**没有网格/缩略图/色卡**。→ 两家都没有“整页翻页”这种交互。

### 4.5 给 864×480 的建议

- 864 宽保持 **5 支（中心 ±2）**、**5 个可点区**（`zx` 按 864/720 等比放大：0,168,360,504,696,864），保留“中间大、两侧退”；若想更大触控区就减到 3 支（中心 + 左右各 1）；
- **不要做整页翻**：`target±1` + 弹簧（stiffness 210/damping 86 可照抄）+ 到头回弹；
- 键位照抄：←/→ 单步、转盘 = →、↑/↓ 切组、SET 装载、PLAY 详情、Fn2 返回；
- 长按 **400 ms / 90 ms**（与 §1 的 keyhook 连发同一套，不要另写一套计时）；
- 底部 scrubber：片数 ≤40 时 12 px/点，>40 时 8 px/点；当前点用 14×4 短线（上游原样）。

---

## 5. 今日生态（12:20Z → 14:50Z）

**采集窗口**：2026-12-12T12:22Z（上一轮截止）→ **14:50Z**（本轮截止，北京 20:22 → 22:50）。
**方法**：GitHub REST（未认证，core 剩余 39 次）+ `raw.githubusercontent.com` + 本机上游快照。所有数字为本轮 API 快照。

### 5.1 时间线（UTC）

| UTC | 来源 | 事件 | 与我们关系 |
|---|---|---|---|
| 12:22:50 | [gpxcam-t1000e](https://github.com/TomaszBojanowski/gpxcam-t1000e) | 推送（GPS 卡项目） | 与 GX9 固件无关；其“文件系统损坏”是 GPS 卡自身存储 |
| 12:22:53 | [我方仓库](https://github.com/angelevil-code/gx9-nova-menu) | 推送 | 我方，不是对手 |
| 12:25:55 | [Lumixora_Week1_Task1](https://github.com/oletivarshitha07-art/Lumixora_Week1_Task1) | 推送（空描述、0★） | 无关 |
| 12:59:09 | [novax9 commit 3d041928](https://github.com/hoangphi01/novax9/commit/3d041928f17fd9904ff5a4adc8ca622b2f119d53) | `docs(limitations)`：新增 **menu-freeze 已知问题（#5）** + AF 半按现场结论 | ★ 他们把“菜单冻结”写进公开 limitations；可抄口径 |
| 13:10:07 | [Imagin-Raw](https://github.com/cristibaluta/Imagin-Raw) | 推送（Mac 看图 App） | 无关 |
| 13:30:12 | [#5 comment 7652443470](https://github.com/hoangphi01/novax9/issues/5#issuecomment-7652443470) | `kaweewattt`：0.1.3AFTEST + Olympus 12-40 亮场半按**冻结**，附视频 | 他们 AF 几何 bug 的新现场；不是菜单持有时长 |
| 13:33:46 | [novax9 commit af3c5f6d](https://github.com/hoangphi01/novax9/commit/af3c5f6d41989d8c33dc80c0a72eb5d24223afcc) | 站点加 Contribute 页（公开 starter kit） | 生态门槛下降；仍非 GX9 新代码 |
| 13:38:35 | [#5 comment 7652563863](https://github.com/hoangphi01/novax9/issues/5#issuecomment-7652563863) | 重插镜头后屏上 `D` 显示 **1280 720**；**pin-point 对焦时不再拉伸** | ★ 在屏取数法有效；给“几何 latch”再加一条证据 |
| 13:42:19 | [ahjsrhj/lumix-ios-geo](https://github.com/ahjsrhj/lumix-ios-geo) | 推送（S9 BLE GPS iOS App） | 邻域，非 GX9 |
| 13:42:30 / 13:48:35 / 13:50:28 | novax9 commits [8c8c191d](https://github.com/hoangphi01/novax9/commit/8c8c191d2db7d5250346afa78ffb0ec6b067c178) / [aca5d867](https://github.com/hoangphi01/novax9/commit/aca5d867a127e36e53d44b20826785b36f379e12) / [840be234](https://github.com/hoangphi01/novax9/commit/840be2343daf73667141cffa95071f9b30b435e3) | 站点/文档/starter kit 重构（payload/、emu/） | **0 行业务代码**；#7 没修 |
| 13:50:30 | novax9 API | `pushed_at`；**27★ / 3 fork / 9 open issues** | 采用面仍小（上一轮 25★/2 fork） |
| 13:55:44 | novax9 API | `updated_at`（来自站点提交） | 非技术 |
| 14:40:02 | novax9 API | #5 `updated_at`（最后可见评论仍 13:38Z） | 判为标签/元数据，无新正文（B） |
| 14:48:15 | [lumix-ios-geo](https://github.com/ahjsrhj/lumix-ios-geo) | 推送 | 邻域 |

### 5.2 三栏

**可借鉴（具体抄什么）**

1. **novax9 的“已知问题页”写法**：每条 = 现象 + 触发镜头/版本 + “Not fixed / 计划修复” + @报告者。我们的 `limitations`/README 可以照这个结构写“菜单第一帧 OSD”“单击丢”两条，避免用户重复报（[limitations.html](https://github.com/hoangphi01/novax9/blob/main/pages/limitations.html)）。
2. **在屏打状态字（`L`/`D`/`u`）**：#5 的 `D=1280 720` 让维护者不用拿到机器就能判几何；我们的 OSD/按键飞行也应在屏角打 `osdon/osdms/kh_n/awaypoll` 一行，用户拍一张即可（[#5 13:38Z](https://github.com/hoangphi01/novax9/issues/5#issuecomment-7652563863)）。
3. **“pin-point 对焦不拉伸”是免费 A/B**：说明拉伸只在某种 AF 显示模式重配时发生；我们查白屏/几何时可把对焦模式当变量（同上）。
4. **Luminol 的 `CONSUME` 模型**：只清匹配的边沿位、其余放行——我们 keyfilter 的“只清组 A”已经是同型，可以在注释/测试里明确写“PASS 其余组”（[s5_key_abi.h](https://github.com/LumiMod/Luminol/blob/main/sdk/include/s5_key_abi.h#L30-L31)）。
5. **FuchaZ 的常驻 keyhook 实测**：`reopen=3 reopenf=0`、`kh_n=3016`、`kfcleared=73`、用户主观“未再吞键”——这是我们自己生态里**唯一在 GX9 上跑通的按键正解**，比 novax9 更有参考价值（[PROGRESS §66](https://github.com/FuchaZ/gx9-firmware-lab/blob/main/PROGRESS.md)）。

**需规避（具体规避什么）**

1. **别把 novax9 的站点/文档提交当“修了 #7”**：12:59–13:50Z 5 个 commit 全是 site/docs/refactor；#7 最后一条仍是 11:52Z 的报告者回答（[#7](https://github.com/hoangphi01/novax9/issues/7)）。
2. **别把 #5 的 AFTEST 当公开构建**：正文仍无附件链接，releases 无 0.1.4；只有用户回报（A）。
3. **别把 `D=1280 720` 当“修好了”**：那是重插镜头后的读数，同一帖仍报冻结（A）。
4. **别把 Luminol 当“GX9 可直接抄”**：它是 S5（MC801 V2.90）的 ABI，地址/包结构完全不同；只能抄模型（A）。
5. **别把 `v[8]` 当跨型号通用字段**：上游 GX80 注释是 UI plane alternate；我们 GX9 才是 OSD 平面 A（§2.8）。

**无价值**

1. `Lumixora_Week1_Task1`（空）、`Imagin-Raw`（Mac 看图）——与 Lumix 固件无关。
2. novax9 的 `get-started/Contribute` 站点重构、`payload/emu` 目录搬家——工程卫生，不是能力。
3. 仓库 `updated_at` 变化（评论/标签导致）——不是代码进展。

### 5.3 四个点名问题的直接回答

| 问 | 答 |
|---|---|
| novax9 新 commit / issue 回复？#7 有新方案？ | 5 个 commit（12:59–13:50Z）**全是站点/文档/重构**；#7 **12:22Z 后 0 条评论、0 修复**；#5 有 2 条新实测（13:30/13:38Z）。 |
| FuchaZ 新提交？ | **没有**。`pushed_at=2026-12-12T08:00:39Z`，HEAD 仍 `09150d1f`（上一轮记录）；他的 keyhook 成果在 08:00Z 前已推。 |
| 新 GX9/Lumix 固件、LUT、菜单注入项目？ | **没有新的 GX9 固件/菜单注入/LUT 项目**。窗口内只有邻域：`lumix-ios-geo`（S9 BLE GPS）、`lumix-s9-act`（12-11 建，S9 FW 0210 RAM 激活，10:02Z 推送）、`gpxcam`。Luminol 停在 12-10。 |
| 有人公开讲过“相机 UI 抢按键”/“OSD 平面压制”？ | **按键：有，但是在源码/论坛里**——Luminol ABI 的 `CONSUME` 注释、NOVA `fw.c` 的 “camera sees no buttons”、CHDK 论坛的 PhySw 10 ms 轮询。**OSD：只有 novax9 公开承认“没压制”**；没有任何人公开给出 GX9 的 `v[8]` 方案。 |

---

## 6. 「未获取到」清单

1. **novax9 对 #7（菜单撕裂）的修复方案**：12:22Z 后无新评论、无业务代码提交；只有 10:07Z 维护者的 stride/pitch 假设和 11:52Z 报告者的五问回答。**未获取到补丁/分支/演示**。
2. **novax9 的按键处理**：他们不 hook 任何东西（#7 报告者原话），因此没有“一次按下=一个事件”的实现可抄。**未获取到**。
3. **任何 GX9 专用的“OSD 平面压制”公开文章/代码**：只有 novax9 的“未解决”自述；Luminol 是 S5 的 compose 覆盖，不是 plane 关断。**未获取到**。
4. **Luminol 的菜单超时值**：在 `s5_ui_mgr.c` / `s5_key.c` 里**没找到**菜单 idle 计时器（只有 toast 到期）；不能给出“它挂多久”的数字，**保守结论是“没有上限”**；不排除计时器在未读的模块里（B）。
5. **CHDK / Magic Lantern 官方仓库**：`chdk/chdk`、`magic-lantern/magic-lantern` 在本轮 GitHub API 均 404；用的是 CHDK 镜像 `pelrun/CHDK` 与 ML 简化分支 `reticulatedpines/magiclantern_simplified`，并把来源标为“镜像/分支”。**官方仓库原文未获取到**。
6. **EOSHD 第 22 页正文**：页面 91 KB 但无 `datetime`/帖子正文可解析（可能反爬/JS）；**未获取到**“固件 dump 工具周末发布”的更新。
7. **FuchaZ keyhook 的源码**：`gx9-firmware-lab` 公开树里只有文档与 `port/gx9_keys.h`，没有 `keyhook.c`；数值来自 `PROGRESS.md` 的日志。**源码未获取到**。
8. **GX9 `v[8]` 的硬件语义**：只有离线 unicorn（`+0x1cc` bit0 清零、UI 字不变）与 navv40 台架日志；**没有真机“对焦框消失/不黑层”的公开记录**。这条只能我们自己做 A/B。
9. **“相机固件读 `0x062191A8`”的外部证据**：没有；我们自己的 A 级报告反而证明它不读。**未获取到**（并建议撤回该前提）。
10. **新的 GX9 LUT/菜单注入项目**：GitHub 搜索 `gx9`（61 个）与 `lumix`（946 个）按 updated 排序，窗口内没有新仓库；**未获取到**。

---

## 7. 复算与资料

### 7.1 算术（B）

```python
print(0.55/55*1000)          # 10.0 ms/scan
print(40*10, 9*10, 8*10)     # 400, 90, 80 ms
print(150*10)                # 1500 ms
print(3016/328)              # 9.195 scans per exchange
print(864//140)              # 6.17 -> 864 上仍按 5 支（中心±2）布局
```

### 7.2 抓取物

`out/research-ui2/raw/`：novax9 commits/issues/comments/repo JSON、FuchaZ commits/repo/PROGRESS、NOVA 上游 repo JSON、Luminol `s5_key_abi.h`/`s5_key.c`/`s5_ui_mgr.c`/`menu_bg.c`、CHDK `kbd.c`/`main.c`/`gui.c`、ML `gui.c`、CHDK tree、EOSHD 页面。清单和 sha256 见 `out/research-ui2/README.md`。

### 7.3 我方代码/报告索引

- `port/gx9/navv41/navanav.c`（`AWAY_KP_MS 5u`、单 latch、`osdpending`、`DEF_HOLD_MS`）
- `port/gx9/navv41/osd_off.c`（`v[8]/v[9]`、install/hide/show、replay）
- `reports/osd-deep-2026-12-08.md`（`v[8]` 字段与 arm-replay 时序）
- `reports/keyswallow-2026-12-08.md`（`0x062191A8` 不是消费点）
- `reports/key-input-gx9.md`（`0x041B58A6/0x041B5C12`）
- `reports/navv38-2026-12-12.md`（latch 卡死/“Fn2 唤不回”）
- `reports/navv40-2026-12-12.md`（menu-scoped OSD 看门狗方案）
- `reports/filmui-research-2026-12-12.md`（novax9 列表 vs 上游货架）
- `out/teammate-patches/README-teammate.md`（keyfilter 0012：`0x041B4F6C`、只清组 A）
- 公开仓库：<https://github.com/angelevil-code/gx9-nova-menu>（`navv41` 是工作树，公开 HEAD 可能落后；引用前以本机文件为准）
