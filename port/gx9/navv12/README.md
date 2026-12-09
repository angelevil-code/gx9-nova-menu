# navv12 — 把 L2 提交排进相机 UI 任务（采纳 `ui_wake` 机制）

> 2026-12-09 · `port/gx9/navv12/` · 产物 `out/GX9LDR_NAVV12.BIN`
>
> **navv12 = navv11 + 一条运输层**：页 0 / 页 9 的 level-2 提交不再由交换钩子上下文直接
> `p_call(0x04270043)`，而是排进**相机自己的 UI 任务**执行（上游 NOVA `native.c` 的
> `ui_call / nv_ui_recv / ui_wait / ui_wake` 形状）。**纯新增目录，navv11 及以下一字未改。**

```sh
sh port/gx9/navv12/build_navv12.sh        # 构建 + 166 静态 + 101 等价 + 247 队列 + 57 发布 guard
python port/gx9/navv12/mk_cards_navv12.py # 两张桌面卡
```

| 产物 | 大小 | sha256 |
|---|---|---|
| `out/GX9LDR_NAVV12.BIN`（封尾） | 232,736 B | `f575485f53452be828973a9ca6a39fd994a490527b41b15c80dc2d21f0ded021` |
| `port/gx9/navv12/out/navv12.bin`（裸包） | 232,696 B | `74eb284a1536c3f2d8cd93cef509ecb552fde4f29f4d12a955adcf45591e5b69` |
| `out/NOVALANG_NAVV12.BIN`（= navv11 的语言包，逐字节不变） | 75,008 B | `7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f` |

父级：navv11 封尾 `08d1b7c0…e6847a`、裸包 `7782e08a…51cafe`（构建前后各校验一次）。
**9 个已发布 BIN（navv2..navv10）与 navv11 的 sha256 在构建前后完全一致。**

---

## 1. 与 navv11 的差异（就这些）

| 文件 | navv11 | navv12 |
|---|---|---|
| `ui_queue.c/.h` | 无 | **新增**：队列、`nv_ui_recv`、12 B relay、`ui_wake`、`UITEST`、证据计数器 |
| `page0_live.c/.h` | 直接 `p_call` | `p0_commit` 拆成 `p0_commit_core(core, save)` + `p0_job` + 包装；`UIQ=1` 走队列，`UIQ=0` 仍调 core(save=1) |
| `page9_live.c/.h` | 同上 | 同上（`p9_*`） |
| `navanav.c` | — | 三个 CFG 键、显示钩子装好之后装 UI 钩子、`unhook()` 里 `ui_release()`、新日志行（仅当 UI 键非 0） |
| `gen_fields.py` | — | 仅路径/注释文本改成 navv12；三张表内容与 navv11 逐字段相同 |
| `check_navv12.py`, `navv12_harness.py`, `test_navv12_{equiv,uiq,guard}.py`, `mk_cards_navv12.py`, `build_navv12.sh` | 无 | 新增 |

页模型（13 页）、页 0/9 的字段地址、证据等级、`P0L1/P9L1/P23L1`、`REAL/P9REAL`、OSDOFF、
MUTEKEY、SMP 发布门全部原样复用。**navv12 只改“谁来调提交器”，不改“调什么”。**

## 2. 钩子：逐字节

```
站点   0x03F6D5B4  原字节 ad f2 2f fc      = bl 0x0421AE16（UI 任务的 msg_recv）
改后   0x03F6D5B4  ea f3 34 f5            = bl 0x04758020（word 0xF534F3EA，offset 0x8301160）
relay  0x04758020  df f8 04 c0            ldr.w r12, [pc, #4]      ; PC=0x04758024，+4=0x04758028
                  60 47 00 bf            bx r12 ; nop
                  <nv_ui_recv|1>         0x04758028 放链接后的 nv_ui_recv|1（Thumb 位）
```

- 装钩前**硬校验**站点 4 字节 == `ad f2 2f fc`；relay 写后回读；站点写后回读。任何一步不符 →
  整条装钩失败（`uihook=0x5x`）、**不留下半装状态**，且**不 REFUSE 飞行**（菜单照常）。
- 站点改/还原都走 navv7 已有的 **SMP 代码发布门** `gx9_code_write()` / `gx9_code_write_words()`
  （IRQ_LOCK + DCCMVAC + ICIALLUIS + BPIALLIS），与 navv11 的 swap/stub/OSDOFF/MUTEKEY 同一扇门。
- 释放只恢复 4 字节站点；**relay 故意不擦**（同 navv11 的 trampoline P0-1 规则：别的核可能还在
  执行这 12 字节）。站点若已不是我们的 BL → 不覆盖，`ui_release_rc=0x55`。

### 为什么必须有 `ui_wake()`

UI 任务平时**阻塞在 `msg_recv(0xC1, sp, -1)`**。改站点只影响“下一次”调用，**不会让已经阻塞
的那次返回**。所以：装钩成功后投 1 条；**每次 `ui_call` 入队后再投 1 条**。唤醒消息就是固件自己
在 `0x03F6D638` 超时时合成的那个 20 字节块，固件对它走与超时**完全相同**的分支（`0x03F6D64A`
→ `0x03F6D5CA`），所以是语义空操作，不会伪造按键/菜单事件。

### ⚠ 0xE8003 vs 0xE8004（对方文档与固件字节的一处出入）

对方分析写“空闲 tick = `{0xC1, 0xE8, 0xE8003, 0, 0}`”，并给
`msg_snd(0xC1, 0xC1, 0xE8, 0, 0xE8003, 0, 0, 10)`。**我们重新从 `03_program.bin` 逐字节复核后
改成 `0xE8004`**：

- `0x03F6D638` 的空闲 tick 代码在 `0x03F6D642` 执行 `ldr r0,[pc,#0xc8]`，字面量地址
  `0x03F6D70C` 的值是 **`0x000E8004`**；随后 `strd r0,r1,[sp,#8]` 把它写进块的第 3 个字。
- `0xE8003` 是 `0x03F6D5C2` 的**分派比较**常量（`sub.w #0xE8000; subs #3`）：收到
  `[sp+8]==0xE8003` 的真实消息会走 `0x03F6D5E4` 快捷分支，而**固件自己的超时路径从不走那条**
  （`0x03F6D64A` 直接 `b 0x03F6D5CA`）。
- 需求里的验收是“与 `0x03F6D638` 合成的 20 字节**逐字节**一致”，所以本版取 `0xE8004`。
  测试 `test_navv12_uiq.py` 直接读 `0x03F6D70C` 的字面量与发出的块比对（`000E8004 vs 000E8004`）。
  若将来要的是“触发 `0x03F6D5E4` 的 idle 快捷分支”，改 `ui_queue.h:UI_TICK_W2` 一处即可，
  但那就不是固件超时路径的字节拷贝了。

## 3. 队列

- **8 个固定槽** `ui_job { fn, a[4], seq, done, ret }`（32 B/槽），head 只由生产者推进（IRQ 锁内），
  tail 只由 UI 任务推进；`ui_call()` 返回 ticket 1..0x7FFFFFFF（溢出回绕），满队列 `-2`，
  未装钩 `-1`。
- `ui_run_jobs()` 按 FIFO 执行 `p_call(fn,a0..a3)`，写 `ret/done` 后才推进 tail。
- `ui_wait(ticket, timeout_ms, *ret)` 轮询 5 ms；`0` 完成、`-1` 超时、`-3` 未知 ticket、
  `-2` 从 UI 任务内部调用（会死锁，直接拒绝）。
- `nv_ui_recv(mbx,buf,tmo)`：`ui_run_jobs(); r = msg_recv(mbx,buf,tmo); ui_run_jobs(); return r;`
  **不切片**：`tmo=-1` 原样传给固件，返回值原样返回，`buf` 不碰。
- **job 内不许阻塞、不许文件 IO**：`p0_job/p9_job` 只做 G_BLOCK 保存/调用/恢复 + 回读 + 把日志
  写进 RAM 环；`a:\NAW10.LOG` / `a:\NAW11.LOG` 由生产端在 `ui_wait` 返回后写。

## 4. CFG

| 键 | 默认 | 含义 |
|---|---|---|
| `UIHOOK=0/1` | **0** | 1 = 装 UI 任务 recv 钩子并投首条唤醒；失败只记日志（`uihook=0x5x`），不 REFUSE |
| `UIQ=0/1` | **0** | 1 = 页 0/页 9 的 level-2 提交走队列；**需要 UIHOOK 装钩成功**，否则有效值自动回 0（直接调用） |
| `UITEST=0/1` | **0** | 1 = 排一个 no-op job 并等 300 ms（`uitest=1 uiself=1` = 在 UI 任务里跑通） |

三个键**全 0**（默认）⇒ 行为与 navv11 **逐字节等价**：帧、日志、补丁字、镜像写审计、文件集全部相同
（`test_navv12_equiv.py`，101 条）。逐字节等价的口径里 `gxld=`/`seal=` 归一化（两张镜像自己的
大小/自校验结论），以及卡面显式写 `UIHOOK=0 UIQ=0 UITEST=0` 时 `cfg=` 多 3 个已解析键——这是
navv11 不认识这三个键的唯一区别。

## 5. 日志（仅当 UIHOOK/UIQ/UITEST 至少一个非 0 时出现这一行）

```
uihook=1 uirecv=1 uijobs=1 uitest=0 uiself=0 uiq=1 uiwk=2 uiwo=0
```

- `uihook=` 1 装好 / 0 未请求或未装 / `0x51` 站点字节不符 / `0x52` BL 编不出来 /
  `0x53` relay 回读失败 / `0x54` 站点回读失败（都已回滚）
- `uirecv=` `nv_ui_recv` 进入次数；`uijobs=` 执行完的 job 数；`uiwk=` 唤醒 tick 数；
  `uiwo=` 生产端等待超时数
- `uitest=` 0 未请求 / 1 成功 / 2 超时或拒绝；`uiself=` 1 = no-op job 在 UI 任务栈上跑
- `uiq=` **有效**开关（UIHOOK 没装成功时 UIQ=1 也显示 0）

事件环里 UIQ=1 超时的行：`p0wr id=000C v=0200 back=0100 ok=0 why=uitimeout`（页 9 为 `p9wr`）。

## 6. 证据来源（具体抄什么 / 具体规避什么）

- **抄**：上游 `repo/developer/src/native.c` 的 `ui_job / ui_call / ui_run_jobs / nv_ui_recv /
  ui_wait / ui_wake / ui_hook_enable / ui_hook_disable` 结构与“先置状态再入队、DMB、IRQ 锁内写
  head、唤醒在锁外”的顺序（`native.c:43-131`）。上游的**切片式** `nv_ui_recv`（30 ms 轮询）
  **没有抄**：本需求明确要求不切片，靠唤醒 tick 结束 -1 等待。
- **抄**：上游 `natmenu.c:217-255` 的 `nm__job`：在 UI 任务里 poke G_BLOCK → 调该页 level-2 →
  回读 → 恢复 0x28 字节块。navv12 的 `p0_job/p9_job` 就是它，只是字段表/页表用 GX9 的。
- **复用**：navv11 已有的 4 字节站点分析、`p_call(0x04270043)` 配方、SMP 发布门、G_BLOCK 保存
  恢复、日志环与文件写入时机。
- **规避**：① 不在 IRQ 锁内 `msg_send`（它会分配池块）；② 不在 job 里写文件/睡眠；
  ③ 不在站点字节不符时“尽量装”；④ 不擦 relay；⑤ 不在 UI 任务内部 `ui_wait`（-2 拒绝）。
- **修正**：对方文档的 `0xE8003` → 固件字节的 `0xE8004`（见 §2）。

## 7. 未证实（真机没跑过，必须按这个读日志）

1. **“等待期间 UI 任务真的会跑”**：离线用串行化模型证过（生产端在 `ui_wait` 入口暂停 → 单独跑
   一次 `nv_ui_recv` → 恢复），真机是并发任务；理论上是独立任务 + `dly_tsk` 让出，但**未证实**。
   失败路径已做：1500 ms 超时 = `ok=0 why=uitimeout`，屏幕保持相机真实值，绝不假装成功。
2. **从 UI 任务上下文调 `0x04270043` 是否 100% 安全**（它自己的锁/重入/栈需求）：**未证实**。
   上游在它的相机上这么做；GX9 固件未验证。UIQ 默认 0 就是为此。
3. **装钩对 UI 消息路径的影响**：每次 recv 多一次 C 调用；唤醒 tick 可能让空闲循环多跑一次。
   **如果 UI 变卡、菜单不稳、按键发涩：把 `UIHOOK` 设 0 整个关掉。`UITEST=0` 不够**
   （它只是不发自测 job，钩子还在）。`UIHOOK=0` ⇒ 站点不读不写、0 唤醒、日志回到 navv11、
   即使 UIQ=1 也自动退回直接调用。
4. 页 0/9 的字段、写面、level-1 交接：沿用 navv11 的“未证实”清单（见 navv11/README）。
5. `ui_release()` 在站点被第三方改写时只报 0x55、不覆盖：**未证实**真机上是否会遇到。

## 8. 测试（本次新增 571 条断言，全部离线）

| 套件 | 条数 | 覆盖 |
|---|---|---|
| `check_navv12.py` | **166** | 契约、navv11 逐文件 sha、三张生成表逐字段、4 个 `p_call` 站点、站点/relay/SMP 门、三键默认/范围、无 libc 助手 |
| `test_navv12_equiv.py` | **101** | UI 全 0 时 vs navv11：帧/日志/六个补丁字/镜像写审计/文件集/调度配方；7 个场景 + 显式写 0 的卡 |
| `test_navv12_uiq.py` | **247** | relay/BL 逐字节、20 B 唤醒块 vs 固件字面量、UIHOOK=0、5 种拒绝、8 槽/FIFO/满/超时/回绕/IRQ 锁/模拟中断、nv_ui_recv 前后顺序与返回值/buf、UITEST uiself、UIQ=1 页 0/9 提交与超时/回退、4 条退出路径、日志格式 |
| `test_navv12_guard.py` | **57** | 9 个已发布 BIN + navv11 + 语言包 + 三个裸包 + 共享语言表 + 796 文件保护清单 |

`build_navv12.sh` 还会跑 navv11 自己的发布 guard（父级门禁）。数字合起来 **571** 条新增断言。

## 9. 两张卡

| 卡 | CFG | 用途 |
|---|---|---|
| `GX9卡-navv12-UI队列` | `OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1 UIHOOK=1 UIQ=1` | 页 0/页 9 的提交在 UI 任务里执行 |
| `GX9卡-navv12-对照` | `REAL=0` + `UIHOOK=0 UIQ=0` | 不装钩、0 唤醒；行为 = navv11（离线逐字节等价） |

**第一次真机建议先跑「对照」卡**：确认相机/菜单/日志与 navv11 一致、且 `uihook=` 字段完全不出现
（= 一次都没装钩、没发唤醒）。再跑「UI队列」卡；一旦发现 UI 卡顿，CFG 改 `UIHOOK=0` 即可整个关掉，
不需要换 BIN。

## 10. 复现 / 门禁

```sh
sh port/gx9/navv12/build_navv12.sh     # 构建 + 全部套件 + 发布 guard；PASS 才写 out/GX9LDR_NAVV12.BIN
python port/gx9/navv12/mk_cards_navv12.py
python port/gx9/navv12/check_navv12.py --elf port/gx9/navv12/out/navv12.elf ...
```

构建会在开始前后各做一次：受保护目录（navv2..navv11、novahold、novanav、hookdraw、repo）的
路径/大小/mtime 清单，以及 9 个已发布 BIN + navv11 的 sha256。任何一项变化就拒绝写出/完成。
