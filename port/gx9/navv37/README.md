# navv36 — navv34（按键 / Fn2）+ navv35（LUT 签名 nonce）+ **修好"采样任务没建起来"**

> 2026-12-12 · 交付目录 `port/gx9/navv36/` · 发布物 `out/GX9LDR_NAVV36.BIN`
> （**272 976 B**，sha256 `8004795d62a5ebc15cd9439ce896cb06870f06f0ba82eae6bd74cb5423e72bc6`；
> 两次独立链接 + 两次封装均逐字节相同）
> 基线：**navv34**（`out/GX9LDR_NAVV34.BIN`，sha256 `ac918b7d…fa6320`）**整目录复制**；再把
> **navv35 的五个 LUT 模块**（`lut_hook.c/.h`、`lut3d_lite.c/.h`、`lut_relay.S`）**原样并入**，
> 并在 `navanav.c` 里做两件事：**nonce 武装**（navv35 F1/F3）与**看门狗兜底采样**（本版新增）。
> navv2..navv35、`repo/`、`_todo.json`、`CURRENT.md`、`verify_all.sh`、其他卡包**一个字节都没改**
> （构建对受保护树 + 39 个已发布 BIN 做前后 sha256 校验）。
> **真机未跑**：结论来自真固件字节（A）、已发布 navv34 BIN 的 unicorn 等价（A）、代码（A）；
> 未证项见 §7 与 `reports/navv36-2026-12-12.md` §8。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 这一版做什么？ | 把 navv34 的按键直通与 navv35 的 LUT 开机修复**合成一张卡**，并修掉 navv34 真机日志里的 **`awaykptask=1` 但 `awaypoll=0`**：采样任务**被内核应了、却一次都没跑**，而 navv34 的兜底**恰好以"acre_tsk 返回 ≤0"为条件** —— 于是在需要它的那一趟里**完全没开**。 |
| `acre_tsk` 为什么没成？ | **不是地址错，也不是负返回被忽略。** ① 地址 `0x03FC2820` 是对的：`out/gx9_dec/03_program.bin`（基址 `0x03E80000`）在 `0x3FC2818` 是 `00 00` 填充、`0x3FC2820` 是 `push {r4-r8,lr}`；Ghidra 的 `gx9_b3e8/03fc2820.c` 是 **192 B**、与 GX80 的 `acre_tsk`（`0x2cc70`）**逐条同构**（同样的 `param_1[2]!=0` / `param_1[4]>199` / `param_1[3]-1<0x1ff` / `*param_1>>2==0` 四道校验）。`out/ghidra/gx9/04142820.c` 只是**同一个函数**在"比真机高 0x180000"的错基址镜像里的标签（`0x04142820-0x03FC2820=0x180000`），不是第二个实现。② 我们的 `T_CTSK` **满足全部四条校验**（task≠0、stksz=1024≥200、pri=210∈1..511、tskatr=TA_ACT=2 ⇒ `>>2==0`），所以它返回的 **`id=1` 是成功码，不是错误码**。③ 那个 id 来自内核**任务指针表**的第一个空槽：`acre_tsk` 内部 `FUN_04265560(table，max)` 从头扫 `table[i]==0` 并返回 `i+1`，表指针在 `0x03FC28E8`（镜像里就是 `0x062107F4`），TCB 在 `0x061FDC00+id*0x144`。**返回 1 ⇒ 它看到的是空表**，而相机自己明明有几十个任务在跑 —— 也就是说这次调用是**在 loader 上下文**里被"另一份内核视图"答的：它"建"了一个我们永远等不到的任务。④ 真机证据完全符合：16.6 s 里钩子跑了 **401 帧**（`frames=401 keyreads=400`），采样任务却 **0 次**（`awaypoll=0 awayhit=0 awayedge=0 awayfed=0`），`a:\NAWAY…` 信标也没被写过。**结论：`acre_tsk` 的返回值不能当作"任务存在"的证据。** |
| 兜底怎么做？ | **不再问返回值，改成无条件采样 + 自己量活。**① **看门狗任务每个 tick 都采一次**（`if (kwwok && st.away && !st.released) away_kp_note(kww, AWAY_KP_SRC_WD);`），**不再**用 `!st.away_kptask` 门控 —— 那个任务是我们**已经证明在跑**的（它写 `a:\NAWAY…` 信标、做拔卡探测、做硬退兜底）；② AWAY=1 时看门狗 tick 从 **250 ms 降到 10 ms**（`EXIT_WD_TICK_MS_AWAY`），拔卡探测/宽限/信标各自仍有自己的节流，**唯一变化是键字被读得更勤**；AWAY=0 仍是 **250 ms**（这是 AWAY=0 逐字节等价的一部分）；③ **一个 tick 只读一次键字**（新读的那个字同时供硬退检查用，`kww = p_peek32(...)` 只出现一次）；④ 采样本身**只做** `p_peek32(cfg.keyaddr)` + 按下沿闩锁，**零文件 I/O、零像素、零合成、零 EGL、零释放**；⑤ 任务仍按 5 ms 建（`KEYPOLL=5`），但**两路共用一个电平**，所以一次按下**只有一个沿**、只出一个 tap；⑥ 新增 **`awayktcb=`（对 TCB 逐字段核对：`'THRD'` 魔术 / 函数入口 / 优先级）、`awayktlive=`（心跳是否在 250 ms 内出现）、`awayktask=`、`awaywdpoll=`、`awaywdfed=`**，下次上机就能一眼看出"任务真的在跑 / 是幽灵 id / 内核直接拒绝"。 |
| navv35 的 nonce 进来了吗？ | **原样并入，逐字节**（`check_navv36.py` B/G 段：五个 LUT 模块与 `navv35/` 的 sha256 相同）。`entry()` 在 `lut3d_init()` 之前调 `lut3d_set_nonce(cfg.away ? 1u : 0u)`：AWAY=1 ⇒ 读两个 unit 的影子、把卡表 serial 的低 24 bit 换成**本趟 nonce**、撞影子就 `+1`，**强制首帧重传**；AWAY=0 ⇒ **不读影子、nonce=0、serial 与 navv34 完全相同**。 |
| AWAY=0 还是 navv34 吗？ | **是，逐字节**（帧 / 整空间 store 审计 / 日志 / 固件补丁字 / 卡文件 / I/O 计数）。`test_navv36_equiv.py` 对**已发布 navv34 BIN** 跑 14 场景 **182 条**。新增的日志字段、boot beacon、LUT 真值字段**全部 AWAY 门控**，AWAY=0 一个字符都不多。 |
| 断言多少条？ | 本版自有 **1 048 条**：静态 **337** + AWAY=0 等价 **182** + AWAY **145** + Fn2 **41** + 采样器 **126** + **兜底 93（新增）** + LUT 开机 **84** + navv31↔navv36 对照 **40**；外加两张卡的自检（`mk_cards_navv36.py`）与父套件（`run_parents.sh`，navv19..navv26 原文件未改，**2 527 条**）。 |
| 上机一句话？ | 插桌面 `GX9卡-navv36-反相`：**第一次开机**取景整幅反相、右上角一个 2×2 品红点；**点一下 Fn2 进菜单、再点回取景**（短按也抓得到，兜底那一路保证）、**按住 2 秒 → `Restored: OK` 并还原**；卡上 `NOVAHOLD.LOG` 看 `awaywdpoll/awayktcb/awayktlive` 三个字段就能判定采样到底走通了没有。 |

---

## 1. 两张卡（桌面，直接拷到 SD 卡根目录）

| 卡 | CFG | 应该看到什么 |
|---|---|---|
| `GX9卡-navv36-反相` | `AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 AWAYDOT=1 REAL=0 AWAYBOTH=1 AWAYLOG=1` + 反相 `NOVALUT.BIN` | **第一次开机**取景整幅反相；右上角 **2×2 品红点**（`AWAYDOT=1`，证明载荷真的跑到 install）；相机 OSD 照常；Fn2 进/出菜单、长按 2 s 释放并 `Restored: OK` |
| `GX9卡-navv36-反相-无LUT` | 同卡，唯一差别 `LUTHOOK=0` | 取景**完全正常**（对照：证明"画面变了"是 LUT 造成的） |

两张卡各 5 个文件：`GX9LDR.BIN`（= `out/GX9LDR_NAVV36.BIN`）、`NOVAHOLD.CFG`、`NOVALUT.BIN`
（反相表 2 948 B，serial `0x5449564E`）、`NOVALANG.BIN`（navv19 语言包 75 008 B）、`怎么做.txt`。
8.3 安全名、无子目录（PAYLOAD-RULES 6）。两张卡**只差 `LUTHOOK` 一行**（构建里是硬检查）。

---

## 2. 本版修的第一个东西：`acre_tsk` 说了 yes，任务却没跑（证据链）

### 2.1 现场那一行

`out/hwlog-2026-12-12-navv34-away-menu.log`（navv34 BIN，真机 18:29）：

```
verdict=HOOKED rel=0 frames=401 suppressed=133 passed=268 keys=1 keyreads=400
away=1 awaystate=menu awaytap=1 awaykp=5 awaykptask=1 awaypoll=0 awayhit=0 awayedge=0 awayfed=0
```

* 钩子在跑（`frames=401`、`keyreads=400`），按键也进了菜单（`awaytap=1`）——但那是**每帧一次**的
  采样抓到的，**不是** navv34 新加的 5 ms 任务（`awayfed=0`：从来没有任何闩锁喂给检测器）。
* `awaykptask=1` 说明 `acre_tsk()` **返回了正值**（navv34 的那一栏打印的是"id>0 ⇒ 1"）。
* `awaypoll=0` 说明 16.6 s 里那个任务**一次循环都没执行**。

### 2.2 为什么"返回值 1"不代表任务存在

1. **地址没错。** `out/gx9_dec/03_program.bin`（基址 `0x03E80000`）：
   `0x3FC2818..0x3FC281F = a1f9002070bd0000`（`0x3FC281E` 起的 `00 00` 是填充），
   `0x3FC2820 = 2de9f041 0400…` ⇒ `push {r4-r8,lr}` / `mov r4,r0`，是真入口。
   Ghidra `gx9_b3e8/03fc2820.c`：**192 B**，四道校验与 GX80 `0x2cc70` 的同名函数**同构**。
   `out/ghidra/gx9/04142820.c` 是同一函数在 `+0x180000` 错基址镜像里的标签
   （`reports/HANDOVER-2026-12-06.md`：「`out/ghidra/gx9/` 按 `0x04000000` 加载，标签比真机高 `0x180000`」）。
2. **参数合规。** `T_CTSK = {tskatr=TA_ACT(2), exinf=0, task, itskpri=210, stksz=1024, stk}` 满足
   `pk->task != 0 && pk->stksz > 199 && 1 <= pk->itskpri <= 511 && (pk->tskatr >> 2) == 0`。
   所以它不会返回 `E_PAR(-17)`；返回 `1` 是**成功 id**。
3. **id 的来历**：`acre_tsk` 先在任务指针表里找第一个空槽
   （`FUN_04265560(table, *max)`：`while(table[i]) i++; return i+1`），再 `FUN_03fc2a24` 填 TCB
   （`TCB = 0x061FDC00 + id*0x144`，`'THRD'` 魔术写在 TCB+0，我们传的 `task` 写在 TCB+0xD8、
   `itskpri` 写在 TCB+0xDC），最后 `FUN_03fa3158` 交给内核的线程创建。
   表指针在 `0x03FC28E8`（镜像里就是 `0x062107F4`）。**返回 1 ⇒ 表第 0 项是 NULL**。
   而相机此刻显然有几十个任务在跑 —— 说明这次调用拿到的**不是那份装着相机任务的表**。
   这正是"在 loader 上下文里调用内核 API"的典型形态：调用被答了，任务对象落在了一个
   **不会被调度**的地方。
4. **结论（写进代码注释）**：`acre_tsk()` 的返回值**不能**作为"任务存在"的证据；
   任务是否在跑**只能自己量**（心跳）或**对着内核的记录核对**（TCB 表）。

### 2.3 navv34 的兜底为什么没救到

navv34 的兜底写在 `nova_wd_tick()` 里，条件是 **`cfg.away && !st.away_kptask`**，
而 `st.away_kptask` 由**返回值**置位（`(id > 0) ? id : 0`）。返回 1 ⇒ 兜底**永远不执行** ——
**恰好在需要它的那一趟里被关掉了**。这就是本版要修的东西。

---

## 3. 修法：无条件兜底 + 量活（全部 AWAY 门控）

```
nova_wd_task():                                     nova_wd_tick():
  dly_tsk(cfg.away                                ┌─ kww = p_peek32(KEYADDR)      ← 一个 tick 只读一次
            ? EXIT_WD_TICK_MS_AWAY(10)            │  （AWAY=1 才读；AWAY=0 保持 navv34 的路径）
            : EXIT_WD_TICK_MS(250));              ├─ 硬退检查复用 kww（不再单独读）
  nova_wd_tick();                                 ├─ if (kwwok && st.away && !released)
                                                  │     away_kp_note(kww, SRC_WD)  ← 无条件采样
away_kp_task():                                   ├─ awayktlive = 心跳是否新鲜（<=250 ms）
  for(;;){ dly_tsk(KEYPOLL=5);                    └─ 信标/拔卡/宽限 照旧
           away_kp_taskpoll++; away_kp_last=ticks();
           away_kp_sample(SRC_TASK); }             两路共用 away_kp_lvl ⇒ 一次按下只有一个沿
```

* **采样成本**：一个 `p_peek32` + 一次掩码判位 + （仅在**新**非零字时）环形缓冲最多 4 次比较；
  **不写**键字、**不碰**帧缓冲、**不开**文件、**不调** `eglWaitClient`、**不做**合成、**不走**释放。
* **决策仍然只在 `hook_swap()`**：采样任务/看门狗只置一个闩锁，钩子把它**合成一次高电平**喂给原有的
  按下沿检测器 ⇒ 恰好一个 tap；下一帧真实采样（位已清）只是重新武装。
* **两路去重**：`away_kp_lvl` 是共享电平，谁先看到沿谁闩锁并把 `away_kp_src` 记成自己，
  钩子消费时按来源分别记 `awayfed=» 全部` / `awaywdfed=» 看门狗来的`。
* **量活**：`away_kp_taskpoll` 只由任务自己的循环 +1（看门狗动不了它），`away_kp_last` 是心跳时刻；
  `awayktlive=1` 当且仅当心跳在 `AWAY_KP_LIVE_MS=250 ms` 内出现过。
* **核对**：`away_kp_tcb_state(id)` 读 `0x03FC28E8` 指向的表、取 `table[id-1]`、判
  `'THRD'` 魔术（+0）、入口（+0xD8）、优先级（+0xDC），**逐字段**给出
  `awayktcb= 0/1/2/3/4`（0 无 id / 1 表里没有这项 / 2 不是 TCB / 3 是别人的槽 / 4 就是本趟这个任务）。
  所有地址先做 RAM 窗口范围检查，**只读**。

### 3.1 新增/改变的日志字段

| 字段 | 含义 |
|---|---|
| `awaykptask=` | **`acre_tsk()` 的原始带符号返回码**（`-1/-17/-33/0/1/7…`）。navv34 打的是"id>0⇒1"，本版改成**原码**，因为正是这个数掩盖了问题 |
| `awaykpset=` | 1 = 返回了正 id（创建"看起来"成功） |
| `awayktcb=` | 0 无 id / 1 表里没有这个 id / 2 不是 TCB / 3 是别人的任务 / 4 = **内核记录里就是本趟这个采样任务** |
| `awayktlive=` | 1 = 采样任务心跳在 250 ms 内出现过；**建了却没跑的任务在这里永远是 0** |
| `awayktask=` | 采样任务自己采了多少次（心跳计数） |
| `awaywdpoll=` | **看门狗兜底采了多少次**（= tick 数）—— 0 就说明连看门狗都没跑 |
| `awaywdfed=` | 兜底抓到的沿被钩子消费的次数（"这次进菜单是兜底救的"） |
| `awaypoll/awayhit/awayedge/awayfed/awaykw` | navv34 的字段全部保留（`awaypoll` 现在是两路合计） |
| `lutsig/lutshadow/lutshadowok/lutnonce/lutnstep/lutlr0/lutnonceon/lutunit/t_install_ms` | navv35 F3 的真值字段（**仅 AWAY=1**；AWAY=0 保持 navv34 的常量打印，逐字节等价） |

---

## 4. 并入的 navv35 东西（F1 / F3）

| 项 | 内容 | 在 navv36 里 |
|---|---|---|
| F1 nonce | `lut3d_init()` 先读两个 unit 的影子 `0x06359738[unit*8]`，把卡表 serial 的**低 24 bit** 换成本趟 `nonce = mix(p_ticks())`，撞影子就 `+1`（最多 3 次），只动 byte0..2，`'L'`/`u16@4`/`"3L"` 全部保留 | 原样（`lut_hook.c`、`lut3d_lite.c/.h` 与 navv35 **sha256 相同**） |
| 武装 | `entry()` 在 `lut3d_init()` 前 `lut3d_set_nonce(cfg.away ? 1u : 0u)` | 新增，**唯一**武装点 |
| F3 真值日志 | `lutflags/lutmode` 从"编译期常量"改成"section 现读值"，并加 8 个证据字段 | 新增，**AWAY 门控**（AWAY=0 仍打 navv34 的常量，保证逐字节） |
| F3 boot beacon | `cfg_load()` 之后、任何门/install 之前写一行 `when=boot` 到 `a:\NOVAHOLD.LOG` | 新增，**AWAY=1 且非 UNINSTALL** 才写 |
| F3 first-LR latch | `lut_relay.S` 记第一次 apply 的 LR（`lutlr0=`） | 原样 |
| `g_logbuf` | beacon 与报表共用一个 4 KiB 缓冲（省 .bss） | 原样 |

**没有并进来的**：navv35 的 AWAY=0 真值日志（会打破"AWAY=0 逐字节等价"这条硬要求）。

---

## 5. 验证（`sh build_navv36.sh` 全跑）

| 套件 | 条数 | 断言什么 |
|---|---:|---|
| `check_navv36.py` | **337** | 6 个源码变了（`navanav.c` + navv35 五件，且五件与 navv35 逐字节）；release 路径唯一；七个 AWAY 键；按下沿/位判定/去抖；像素判据只记录；两缓冲；notice；信标；**采样器：一次采样一次 load、零文件/零像素/零合成/零释放、闩锁只在直通与菜单合并、两路共用一个电平**；**兜底：无条件、一个 tick 一次 load、10 ms tick、TCB 逐字段核对、量活**；nonce：比较规则（byte3 忽略）、先读影子后定签名、唯一武装点、只在 AWAY 武装 |
| `test_navv36_equiv.py` | **182** | **AWAY=0 与已发布 navv34 BIN 逐字节等价**（14 场景：帧 / 整空间 store / 日志 / 补丁字 / 卡文件 / I/O 计数；含 `acre_tsk` 调用数相同） |
| `test_navv36_away.py` | **145** | 直通不抢屏、LUT 在直通里活着、按下沿切菜单、长按 `Restored: OK`、两缓冲、信标、UNINSTALL 优先、签名仍然"是我们的"（按固件比较规则判，nonce 在低 24 bit） |
| `test_navv36_fn2.py` | **41** | 检测器：按下沿 / 位判定 / 去抖 / 松开不是事件 / 长按 |
| `test_navv36_kp.py` | **126** | 采样任务只为 AWAY 建；一次采样=一次 load 且零副作用；**A/B 对照（KEYPOLL=5 出菜单，0 丢失）**；`keys=` 增长；不伪造抑制；tap/hold 语义不变；**K8：拒绝 / 幽灵 id / 真任务三种情况兜底都工作**、两路只出一个沿；键字环 |
| **`test_navv36_fallback.py`** | **93** | **本版的核心**：F1 `acre_tsk` 拒绝（−1/−17/−33）返回码带符号、兜底照采样；**F2 幽灵 id（真机那一趟）→ 菜单仍然打开、`awaywdfed=1`、一次 tap**；F3 TCB 字段不对 → `awayktcb=3/2`；F4 真 TCB → `awayktcb=4`；F5 兜底速率=tick 速率、每个 tick 恰好一次 load、AWAY=0 不采；**F6 短按（只存在一个 10 ms tick）也能 tap**；F7 两路一沿；F8 200 次采样零写/零像素/零 EGL；F9 AWAY=0 日志里没有任何兜底字段；F10 释放路径唯一且幂等 |
| `test_navv36_lutboot.py` | **80** | **门闸仿真**（真固件 `0x0403E87E` 的指令流）：修复前"影子=签名→不传"、修复后"签名不同→上传"（unit 0/1、比较器字段规则、影子命中 `+1`、连续开机、nonce 公式复算）；F3 真值/字段/LR/beacon；AWAY=0 不打 nonce/真值字段（等价性要求）；`t_install_ms=` |
| `test_navv36_rootcause.py` | **40** | 已发布 navv31 与本 BIN 的对照：navv31 没有采样器字段、navv36 有；两者都每帧读键（否证"直通不轮询"） |
| `mk_cards_navv36.py` | 两张卡自检 | 卡上 CFG、LUT 武装、F1/F3 字段、`AWAYDOT` 点、Fn2、长按、还原 |
| `run_parents.sh` | **2 527** | navv19..navv26 的 15 个父套件，**原文件未改**跑在本 BIN 上 |

**合计本版自有 1 048 条**（要求 ≥400）。

---

## 6. 上机读什么（下一趟 30 秒判定表）

| 现象 | 读哪 | 含义 / 下一步 |
|---|---|---|
| 反相 + 品红点 | `verdict=HOOKED`、`lutf/apbl>0` | 正常，收工 |
| 短按 Fn2 出不了菜单 | `awaywdpoll=` | **>0** ⇒ 兜底在工作，看 `awayhit/awaykw`（键字里有没有那一位）；**=0** ⇒ 连看门狗都没跑（下一个要修的是看门狗任务的存活） |
| `awaykptask` 还是 1、`awaypoll` 还是 0 | `awayktcb=` / `awayktlive=` | `awayktcb=1` + `awayktlive=0` ⇒ **幽灵 id 得到真机确认**（本文 §2 的结论）；此时功能应已由 `awaywdpoll>0` 顶上 |
| `awayktcb=4` 且 `awayktlive=1` | `awayktask=` 增长 | 任务这一次真的建起来了（说明 loader 上下文与内核视图在不同启动路径上不一样，值得单独追） |
| 看不到反相 | `when=boot` 那行、`lutsig/lutshadow/lutnstep` | navv35 F1/F3 的判据原样可用 |

---

## 7. 未证（真机未跑）

1. **看门狗任务在本卡的 10 ms tick 上是否真的按 10 ms 跑**：`dly_tsk` 的粒度是内核常量，真机未测；
   即使按 10 ms 取整也仍是 **100 Hz**（navv34 的每帧 ≈24 Hz 的 4 倍）。
2. **`acre_tsk` 在本载荷上下文里为什么被"另一份内核视图"答**：本文给出的是**由返回值/表/TCB 推出的
   机制**，不是断点实证；`awayktcb=`/`awayktlive=` 就是下一次上机用来证实/否证它的两个字段。
3. **10 ms tick 对取景/功耗的影响**：离线只能证明它每个 tick 只多一次 load + 若干比较，无文件、
   无像素、无 EGL；真机流畅度未测。
4. **navv35 门闸仿真用到的固件常量**（`0x0403E87E`、`0x05ECE76C`、`0x06359738`）沿用 navv35 报告
   `reports/lut-boot-timing-2026-12-12.md` 的取证，本版**未重新取证**（只做回归）。

---

## 8. 目录/文件

| 文件 | 作用 |
|---|---|
| `build_navv36.sh` | 一条命令全链：受保护树/已发布 BIN 前后 sha256 → 编译 → 两次链接比对 → 封装 → 静态 337 → 等价 182 → AWAY 145 → Fn2 41 → 采样器 126 → **兜底 93** → **LUT 开机 80** → 根因对照 40 → 父套件 → 出 `away-evidence.txt` → 发布 BIN → 两张卡 |
| `check_navv36.py` | 静态检查 337 条 |
| `test_navv36_equiv.py` | AWAY=0 与已发布 navv34 的逐字节等价（182） |
| `test_navv36_away.py` / `test_navv36_fn2.py` | navv31/34 的 AWAY 与检测器语义原样（145 / 41） |
| `test_navv36_kp.py` | 采样器（126，含三种 `acre_tsk` 结局） |
| **`test_navv36_fallback.py`** | **兜底专项（93）** |
| `test_navv36_lutboot.py` | navv35 的签名 nonce 门闸仿真（80） |
| `test_navv36_rootcause.py` | navv31↔navv36 对照（40） |
| `mk_cards_navv36.py` / `check_cfg_navv36.py` | 两张卡 + 卡 CFG 检查器 |
| `navv36_harness.py` | unicorn 机器：`acre_tsk` mock（可选"真 TCB / 幽灵 id / 拒绝 / 字段错"）、影子页、任务表 |
| `quick_build.sh` | **只是迭代辅助**：只重编 `navanav.c` 并复用上次目标文件重链；交付 BIN 由 `build_navv36.sh` 产出 |
