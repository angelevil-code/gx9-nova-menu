# navv22 — 一等公民的"退出 NOVA / 回到相机标准状态"

> 2026-12-11 · 交付目录 `port/gx9/navv22/` · 发布物 `out/GX9LDR_NAVV22.BIN`
> 父版本 navv19（`out/GX9LDR_NAVV19.BIN`，sha256 `c737e1bd…c57273`，只读输入）
> 用户要求（原话）："**一旦我们不用 nova 的时候，我们得能回到相机的标准状态。**"
> 真机未跑：本版证据来自真固件字节 + unicorn + 源码断言；见 §7。

---

## 0. 一句话结论

navv19 的一切行为保留；navv22 只加"怎么走"：

1. **菜单最后一行 `Exit NOVA`**：SET → 还原全部站点 + OSD 平面 + LUT section → 画一帧
   `NOVA removed. Camera restored.` + `Restored: OK`（约 2 秒）→ 交还屏幕，之后任何键都不会
   再接管（除非重启/重新插卡）。
2. **拔卡自卸载**：专用看门狗任务每 2 秒尝试打开 `a:\NOVAHOLD.CFG` 或 `a:\GX9LDR.BIN`；
   连续 2 次失败（防抖）→ `cardgone=1` + 同一条释放路径 + 停屏。
3. **硬退**：`KEY_BACK + KEY_AFAE` 同时按住 ≥2 秒，不依赖菜单状态；单按 BACK 仍是 Fn2，
   单按 AFAE 不动作。
4. **回读校验 + 可信报告**：每个改过的站点回读 4 字节、OSD 平面位与 LUT mode 同样回读；
   日志 `restore=ok/FAIL`、`rbad=`、逐站点 `site=<addr>:<orig>/<read>`；屏幕给
   `Restored: OK` / `Restored: CHECK (n)`。
5. **`UNINSTALL=1` 卸载卡**：只还原、不装钩、不画一帧、不接管屏幕，写一条
   `when=uninstall verdict=UNINSTALL` 日志。

**释放路径只有一条实现**（`nova_release_run()` / `nova_release_finish()`）；Fn2 / 菜单项 /
拔卡 / 硬退 / 预算到期 / 首帧超时 / 安装失败回退全部调它。它本身不写卡（静态检查证明），
日志由每帧服务或看门狗任务写；幂等，`st.released` 之后不再写任何固件字节。

不触发任何新动作时与 navv19 **逐字节等价**（帧、`NOVAHOLD.LOG`、站点字、CPU store、卡文件；
`test_navv22_equiv.py` 30 checks）。

---

## 1. 四个触发点（都调同一条释放路径）

| 触发 | 怎么触发 | 提示帧 | 日志 |
|---|---|---|---|
| `EXIT_FN2` | NAV 模式按 `KEY_BACK`（Fn2） | 无（navv19 原行为） | navv19 原字段（`rel=`）；只有回读失败才加 `restore=FAIL` |
| `EXIT_MENU` | 最后一页最后一行 `Exit NOVA` 按 SET | 有，约 2 s | `exit=menu released=1 restore=ok …` |
| `EXIT_CARD` | 看门狗连续 2 次打不开卡 | 有，约 2 s | 同上 + `cardgone=1` |
| `EXIT_HARD` | `BACK+AFAE` 同时按住 ≥2 s | 有，约 2 s | `exit=hard …` |
| `UNINSTALL=1` | 插卡即执行（entry 里，装钩之前） | 无（不接管） | `when=uninstall verdict=UNINSTALL …` |

预算 `FRAMES`/`HOLD` 到期、首帧超时、安装失败回退也走同一个函数，但 `reason=EXIT_NONE`，
因此**日志字段与 navv19 完全相同**（等价性测试覆盖）。

### 唯一的物理排序约束（重要）

"还原所有站点 → 画提示 → 约 2 秒 → 停止接管屏幕"不能随意换序：**漏斗站点就是"接管"本身**。
若先还原漏斗，相机的下一次交换会立刻覆盖提示帧。所以实现是：

1. 还原其它所有站点（mute / OSD / LUT / UI）并逐个回读；
2. 把 720×480 提示帧画进冻结的前缓冲（纯 RAM/FB，无固件写）；
3. 继续抑制交换 **`EXIT_HOLD_MS=2000 ms`**，让提示留在屏幕上；
4. 到点才还原漏斗站点 —— 这一刻就是"相机拿回屏幕"，随后 `st.done=1`，陈旧 B.W 一律放行。

### 2 秒提示与"停屏"的可见判据

- 提示帧内容：`NOVA removed. Camera restored.` + `Restored: OK`（或 `Restored: CHECK (n)`）
  + `The camera has the screen back. Power off, or keep shooting.`
- 2 秒内：`eglSwapBuffers` 不被真正执行；2 秒后下一次交换真实执行。
- 之后按 Fn2 / SET / BACK 都不会重新装钩（`st.done=1` 让陈旧 B.W 直接放行）。

---

## 2. 回读校验与可信报告

释放后对**每个本飞行改过的站点**回读 4 字节并与分析原值比较：

```
site=0480A442:B5704A40/B5704A40     漏斗
site=0407F9AA:B0CEB510/B0CEB510     OSD applier（OSDOFF=1 时）
site=041B5C2C:FA90F7FF/FA90F7FF     MUTEKEY=2（或 0x041B4EE4 for MUTEKEY=1）
site=03F6D5B4:FC2FF2AD/FC2FF2AD     UIHOOK=1
site=0403F31E:FB37F7FF/FB37F7FF     LUTHOOK=1
osd=1/1                               相机 OSD 平面控制位（1=可见）
lutrb=0/0                             LUT section mode（标准态 0）
restore=ok  rsite=5  rbad=0 rel=0
```

`restore=ok` 只在**回读值**全部等于 want 时为真；任何一个不等 → `restore=FAIL` + `rbad=n`，
屏幕显示 `Restored: CHECK (n)`。报告从不篡改 `got`。

---

## 3. 看门狗任务（为什么不是 UI 任务 / 渲染回调）

既有硬约束：**UI 任务和渲染回调不做文件 IO**。所以"每 N 秒打开一次卡文件"放在一个**专用
kernel 任务**里：`acre_tsk()`（0x03FC2820，上游 NOVA 自己在 `repo/developer/src/fw.c:607-609`
用同一个 API 创建任务），静态 4 KiB 栈，优先级 200（低于相机 UI 任务）。任务每 250 ms 醒一次，
只有每 2 s 才真的 `p_fopen()` 一次：

- 打开 `a:\NOVAHOLD.CFG` 或 `a:\GX9LDR.BIN` 任一成功 = 卡在；
- 连续 2 次都失败 = 卡已拔出 → `cardgone=1`，请求交换服务执行释放；
- 卡在时计数器复位（防抖）；失败-成功-失败不会累积。

`hook_swap`（渲染回调）里**没有** `p_fopen`/`nova_card_present`（静态检查 D25 断言）。
若 `acre_tsk()` 失败：释放路径仍可用（菜单/硬退/Fn2），卡上显式写 `EXITWATCH=1` 时日志会写
`wd=0`，不伪装成功。若交换服务卡死超过 1 s，看门狗在 500 ms 宽限后自己完成释放（没有提示帧，
但相机一定拿回代码/屏幕）。

---

## 4. `UNINSTALL=1` 卸载卡

插上就执行、装钩之前返回：

- 五个已知站点：已是原值=通过；仍是**本镜像的精确 patch 字**=写回原值并回读；别人的字=不动、报 FAIL。
- OSD 平面：若控制位是 0，调用相机自己的 visibility builder 一次把它恢复（同样的 lock 0x13 配方）。
- LUT section：只有 LUT 站点确实是我们的钩子时才 `lut3d_disable()`（flags/value/mode=0）；
  从未装过钩的相机不动操作者自己的 LUT 状态。
- 不装任何钩、不画一帧、不创建看门狗任务、不接管屏幕；只写一条
  `when=uninstall verdict=UNINSTALL restore=ok …` 日志。

---

## 5. 与 navv19 的等价性

`test_navv22_equiv.py`（30 checks）在**不触发任何新动作**的飞行上比较 navv19：

- E1 冻结帧逐字节相同；
- E2 `NOVAHOLD.LOG` 逐字节相同（只 mask 每镜像自己的 `gxld=` 字长）；
- E3 站点字相同；E4 CPU store 审计地址/大小相同（PC 因代码布局不同而不同，不计）；
- E5 卡文件集合与内容相同；E6 没有 `wd=/exit=/cardgone=/site=` 新字段；
- E-B 预算到期释放（navv19 旧路径）也逐字节相同 —— 因为 `reason=EXIT_NONE` 不打印新字段；
- E-C 只有卡上显式写 `EXITWATCH=1` 时，navv22 才多一个 `wd=1`（navv19 忽略未知键）。

Fn2 路径同样保持 navv19 的最终日志；只有回读**失败**时才追加 `restore=FAIL rbad=n`
（不为了测试好看而隐藏失败）。

---

## 6. 产物、卡与复算

| 产物 | 说明 |
|---|---|
| `out/GX9LDR_NAVV22.BIN` | 封尾版（raw 249,672 B + 40 B GX9S），sha256 `42e97f27…846142`，entry 0x00A13008 |
| `out/NOVALANG_NAVV22.BIN` | navv19 语言包逐字节副本（75,008 B） |
| `port/gx9/navv22/out/` | elf/disasm/nm/size、sealed/raw、build-info |
| 桌面 `GX9卡-navv22-写-最小` | REAL=1 OSDOFF=1 + `EXITWATCH=1`（四个出口） |
| 桌面 `GX9卡-navv22-卸载` | `UNINSTALL=1`（插上就还原，不接管） |
| 桌面 `GX9卡-navv22-零写` | REAL=0 + `EXITWATCH=1` |

```sh
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/navv22/build_navv22.sh     # 编译 + 123 静态 + 1151 断言 + 三张卡
```

套件与断言数（本次构建）：

| 套件 | 断言 |
|---|---|
| `check_navv22.py` 静态 | 122 |
| `test_lut3d_pack.py` / `test_lut3d_hook.py` | 39 / 91 |
| `test_navv22_whitelist.py`（继承） | 392 |
| `test_navv22_fixes.py`（继承） | 209 |
| `test_navv22_evidence.py`（继承） | 117 |
| `test_navv22_equiv.py`（新） | 30 |
| `test_navv22_exit.py`（新） | 150 |
| **合计** | **1,151** |

---

## 7. 回到标准状态的三种方法（用户可读）

1. **菜单里 Exit NOVA**：最后一页最后一行 → SET。出现
   `NOVA removed. Camera restored.` / `Restored: OK`；约 2 秒后相机自己刷帧。
   看到 OK 就可以关机或继续拍；之后按 Fn2/SET/BACK 都不会回到 NOVA。
   出现 `Restored: CHECK (n)` 时看 `a:\NOVAHOLD.LOG` 的 `site=` 行，并按第 2/3 条兜底。
2. **拔卡（自卸载）**：直接拔出 SD 卡；看门狗约 2 秒后还原全部站点并停止接管屏幕。
   卡真的拔掉时没有可写介质，`cardgone=1` 的证据在屏幕与 RAM；下次插卡是另一趟飞行。
3. **拔电池 ≥2 分钟（物理清除，兜底）**：所有站点都在 RAM，断电 2 分钟后 100% 回原厂。
   不需要载荷配合，也是唯一对"野值/别的固件写坏"同样有效的办法。不确定时的最终答案。

**判据**：屏幕 `Restored: OK`；日志 `exit=… released=1 restore=ok rbad=0` 且每行
`site=<addr>:<want>/<got>` 的 want==got、`osd=1/1`、`lutrb=…/…`、`rel=0`；退出后交换是相机
自己的，再按 Fn2/SET 不会回到 NOVA；兜底是拔电池 2 分钟。

---

## 8. 未证 / 边界（明说）

- **真机未跑**：四个触发点、2 秒提示帧、`acre_tsk` 看门狗、`UNINSTALL=1` 都是离线验证
  （unicorn 跑真 BIN + 真固件字节）。真机日志为准。
- **`acre_tsk` 可用性未证**：上游 NOVA 用同一 API 创建任务，但本载荷的调用上下文（卡挂载
  回调）没有真机数据；失败时 `wd=0`，菜单/硬退仍有效，只是拔卡自卸载不可用。
- **拔卡当次没有日志**：卡真的拔掉时没有可写介质；`cardgone=1` 的证据在屏幕与 RAM。
  下一次插卡是新的一次飞行，不会看到上一次的 `cardgone`。
- **提示帧 2 秒依赖交换回调仍在跑**：若 UI/交换回调整个卡死，看门狗在宽限后完成释放但
  画不出提示（屏幕可能停在最后一帧）；这是"先保证回到标准状态"的取舍。
- **释放后不再装钩**：`st.done=1` 在 RAM 里；断电/重启后重新插卡才会重新安装，这是设计。
- **卸载只认自己的字**：站点是野值（别的程序/固件）时不动它，报告 `restore=FAIL`；这与
  navv19 的 fail-closed 一致，不是"任何崩溃都能自愈"。
- **LUT 标准态**：只有本项目的 LUT 钩子残留时才把 section 关到 flags/value/mode=0；
  从未装钩的相机不动操作者自己的 LUT 状态。
