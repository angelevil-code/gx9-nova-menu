# 红队报告：navv15 崩溃熔断（FUSE）的失效路径

> 2026-12-09 · 红队 `fuse-adversary` · 只读攻击（不改 `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、卡包）
> 复算对象：`port/gx9/navv15/out/navv15.sealed.bin`（= `out/GX9LDR_NAVV15.BIN`）
> sha256 `ce62262042a80a2b5c46aa5fe79233964223c228885755a2660edc644e8a31bf`，240,860 B
> 机器：unicorn 2.1.4 + `navv15_harness.py`（**不修改**，只 import）+ 真固件字节（`out/gx9_dec/03_program.bin` 由 `OsdMachine` 映射到 0x03E80000，IDGATE 读的就是这些字节）
> 脚本：`out/redteam-fuse/rt_fuse.py`；输出：`out/redteam-fuse/results.txt` / `results.json`
> 复算量：**92 次真实 `entry()`、83 条断言、0 失败**；同一 BIN 上原套件 `test_navv15_gate.py` 复跑 **494/0**（`out/redteam-fuse/baseline-gate.log`）

---

## 0. 结论先行

1. **8 条必答攻击里，只有 2 条完全拦住：**
   - **#5 IDGATE 交互**：身份拒绝不写 `stage=3`、不写文件、不调 `fuse_arm`；一次身份不符本身**不会**永久拒绝。
   - **#6 SAFE 优先级**：`refuse=` 报 `safefile`；`fuse_arm` 调用 0 次；只写一次 `stage=4`；计数保留。

   其余 6 条：**#1、#3 部分**（#1 只改字节被 CRC 拦、重算即绕过；#3 当飞 fail-closed、但一次事故永久锁死），**#2、#4、#7 没拦住**，**#8 未证且是最危险的一条**。

2. **最严重的一条不是"少记一次崩溃"，而是熔断的唯一持久化状态本身不可信：**
   `A:\GX9BOOT.RUN` 是**唯一副本**，`p_file_write()` 用 **truncate 打开 → 写 → close**，**丢弃 `fs_close()` 的返回值**，写完的"回读"又走**同一个 FS/缓存**；`gx9.h` 没有 `fs_sync/fs_flush`。
   - 如果 `fs_close` 不保证落盘（真机未证）：掉电后回到旧 `READY/fail=0`，**崩溃一次也不计，熔断完全不生效**（A8）。
   - 如果写到一半失败/掉电（包括**代码自己已经检测到并拒绝**的写失败）：卡上留下 0 B 或半截文件，**下一次开机按 fail=3 处理，从此永久拒绝**（A3、A3b、A3c）。
   - 两个方向都指向同一句话：**这个 64 B 写的语义没有被证明，而整个熔断都押在它上面。**

3. **已经用 unicorn 证明的"窗口外失效"：**
   - `fuse_arm()` 之前的任何崩溃/挂死**一次都不计**（A9）。在 `idgate_check` 处连崩 5 次，卡上连 `GX9BOOT.RUN` 都不会出现。
   - `fuse_ready()` 之后的崩溃**一次都不计**（A13）。第一帧写 READY 之后再崩，下一飞仍然 `fail=0`。
   - 间歇崩溃（崩一次、好一次）**一次都不计**（A12）：成功一飞就把 fail 清 0，4 次崩溃后卡上仍是 `ARMED/fail=0`。

4. **一个合法配置会自锁：`DRAW=0`。** 前 3 飞都正常装钩（`funnel` 已改），但因为按配置不画第一帧，永远不写 READY；`fail` 0→1→2，**第 4 飞被自己的熔断拒绝**，零崩溃（A4）。

5. **恢复只有一条路：关机、拔卡、删掉 `A:\GX9BOOT.RUN`。** 相机本身不会变砖（拒绝后走原厂路径），但**这张卡上的 navv15 会永久沉默**；现场没有读卡器/电脑的用户等于被锁死。

> **"它给的安全感是假的"——准确地说：**
> 对**"装钩后到第一帧之间"的确定性崩溃循环**，它是真的（3 次 → 第 4 次零固件写）。
> 对**"载荷会把相机搞坏"这个整体承诺**，它是假的：窗口外不计数、间歇崩溃不计数、一次写失败/掉电就能永久锁死、一次瞬时读错误就能把熔断清零、换卡/改一行 CFG 就能重置。它保护的是一个**很窄的窗口**，却以"崩溃熔断"的名义给出了**全局安全**的暗示。

---

## 1. 攻击对象与方法

### 1.1 状态机（按源码，不按文档）

```
entry()
  payload_verify → init_mem → ui_init → cfg_load
  gate_eval()                         ← 只读；SAFE > FUSE > IDGATE
      fuse_probe(): 读 64 B
        n < 0            → FRESH (boot=0 fail=0 stage=0)
        n != 64 / !valid → CORRUPT (fail=3)
        stage==ARMED     → fail++（只在内存）
        stage==READY     → fail=0（只在内存）
        stage==其它      → 不变
        boot++（只在内存）
      SAFE 文件存在     → stage_force(4) → return safefile
      CORRUPT/fail>=3   → stage_force(3) → return fuse
      IDGATE 失败       → return idgate（不写）
  … lut3d_init / nav_store_load / settle(3000 ms) / rec_load 等待(<=10000 ms) …
  [如果 rec_load 失败 → return REFUSE（仍在 fuse_arm 之前，不写）]
  fuse_arm()                          ← 写 ARMED + 回读 64 B
  install()                           ← 第一次固件写
  … ui/osd/mute/lut …
  compose()                           ← 第一帧
  fuse_ready()                        ← 写 READY + fail=0（仅 cfg.draw）
  log_entry()
```

关键代码位置：

| 行为 | 位置 |
|---|---|
| `fuse_probe()`，`n<0` 即 FRESH | `port/gx9/navv15/fuse.c:130-165`（`n<0` 在 136，CORRUPT 在 140-145，ARMED/READY 记账在 156-160） |
| `fuse_write()`：truncate 写 + 回读 | `fuse.c:96-117` |
| `fuse_arm()/fuse_ready()` | `fuse.c:173-186` |
| 闸门顺序 | `port/gx9/navv15/navanav.c:2227-2272` |
| settle / rec_load（**在 arm 之前**） | `navanav.c:2408-2424` |
| `fuse_arm()` 紧邻 `install()` | `navanav.c:2447-2456` |
| 第一帧 + `fuse_ready()`（仅 `cfg.draw`） | `navanav.c:2555-2563` |
| `p_file_write()`：写模式 truncate、忽略 `fs_close` | `port/gx9/navv15/plat_gx9.c:53-60` |
| FS API 没有 sync/flush | `port/gx9/sdk/gx9.h:11-16` |

### 1.2 方法

- 每个"开机"都是**真的把 seal 过的 navv15 镜像装进 unicorn、从 `entry()` 跑到底**；卡文件用 `navv15_harness.py` 的 mock FS 播种/读取。
- "崩溃"用**代码钩子在真实符号入口抛异常**模拟（与项目自己的 G2 同一手法）：`compose`、`idgate_check`、`rec_load`、`log_entry`。这不是改载荷，只是让飞行停在真实指令地址。
- "写失败"用两种 harness 没有的新探针：
  - `drop_fuse_write_at=N`：第 N 次对 `A:\GX9BOOT.RUN` 的 `fs_write` 返回成功但**不落字节**；因为写模式 `fs_open` 已经 truncate，卡上结果是 **0 B**（这正是"写失败"在真实 FAT 上最坏的样子）。
  - `read_error_paths`：`fs_open` 成功、`fs_read` 返回 `0x80000000`（`gx9.h:14` 的 `0x8000xxxx` 错误），可选只错一次。
- 枚举了 15 个场景、92 次开机；每个场景的观察值全部落在 `results.json` 的 `checks` 里，0 失败 = 脚本的预期与实测一致。

---

## 2. 攻击清单

> 结果口径：**拦住** = 攻击目标未达成；**部分** = 当飞被挡住但换个输入/后果失控；**没拦住** = 目标达成；**未证** = unicorn 无法判定真机行为。
> 严重度：**致命** > **高** > **中** > **低**。

| # | 攻击方式 | 结果 | 证据（代码行 / 测试 / 复算） | 严重度 |
|---|---|---|---|---|
| **1** ★ | 3 次崩后手动把 `stage` 改回 2；CRC 是否保护 | **部分**：只改字节被 CRC 拦；**重算 CRC / 恢复快照直接绕过** | 复算 A1：只改 `stage=2` 或 `fail=0`、CRC 不动 → `REFUSE`（CRC 校验挡住）；`fuse_pack(fail=0,stage=READY)` → **HOOKED**，`fail=0`。CRC 只覆盖 `+0x00..+0x0f`（`fuse.c:85-92`），无密钥 | 中 |
| **2** ★ | 保存 `fail=0,stage=2` 的完整 64 B 快照，崩 3 次后写回 | **没拦住**：第 5 飞 HOOKED，`boot` 从 4 回退到 2、`fail` 回 0 | 复算 A2：先飞一次存快照（`boot=1 fail=0 stage=2 seq=2`），3 次崩 → 第 4 飞 `refuse=fuse`；写回快照 → **HOOKED**。`seq` 从 2 继续 +2=4，没有任何地方比较它；`boot`/`seq` 都不防回滚 | 中 |
| **3** ★ | 并发/撕裂写：ARMED 写一半掉电 → 半新半旧 → 读 CRC 不匹配 → fail=3 | **部分（fail-closed，后果失控）**：4 种撕裂形态全部立即 `REFUSE fail=3`，重写成 `stage=3`；之后连开 3 次仍拒绝，**只有删文件才恢复** | 复算 A3：0 B / 40 B / 64 B（fail 改了 CRC 旧）/ 64 B 全 FF → 全部 `refuse=fuse fail=3`；之后 3 次仍 `REFUSE/fuse/stage=3/fail=3`；删文件 → HOOKED。`fuse.c:140-145` 把"存在但不可用"直接等同 3 次失败，`navanav.c:2256-2261` 再写 `stage=3` | 高 |
| **4** ★ | `DRAW=0` 的卡连续插 3 次 → 永不写 READY → 被自己的熔断锁死 | **没拦住（自锁）**：前 3 飞都 HOOKED 且已装钩，`composed=0`，`fail` 0→1→2；第 4 飞 `REFUSE fuse`，零崩溃 | 复算 A4：`cfg(DRAW=0)` 3 次，`funnel` 三次都被改；第 4 次 `stage=3 fail=3`。`fuse_ready()` 只在 `if (cfg.draw)` 内（`navanav.c:2542-2563`） | 高 |
| **5** ★ | IDGATE 拒绝时 `stage` 写什么？会不会一次身份不符永久拒绝？ | **拦住**：不写 stage、不写文件、不调 `fuse_arm`；单独一次不符不会永久拒绝；但**日志 `stage=` 是文件旧值，`fail=` 是内存值**，会误导 | 复算 A5：`READY/fail=0` + 坏机型串连开 5 次 → 全 `refuse=idgate why=0x34`，文件逐字节不变；`ARMED/fail=0` + 坏串连开 5 次 → 日志 `fail=1 stage=1` 但文件仍 `fail=0 ARMED`；身份修好后只补记 1 次 | 低 |
| **6** ★ | `GX9SAFE.TXT` 与熔断同时触发，`refuse=` 报哪个？会不会先写 ARMED 白记一次失败？ | **拦住**：`refuse=safefile`；`fuse_arm` 0 次；`seq` 只 +1；`fail` 保留 | 复算 A6：`ARMED/fail=2` + SAFE → `stage=4 boot=10 fail=3 seq=10`，`fuse_write_n=1`、`arm_calls=0`；删 SAFE → 立刻 `refuse=fuse`（计数被保留） | 低 |
| **7** ★ | 两张卡 A/B 交替插，能否永远不触发熔断（每次都崩）？ | **没拦住（部分）**：不是"永远"，是**崩溃预算 = 3 × 卡数**；A/B 各 3 次共 6 次崩，第 7/8 次才各自熔断；全新 C 卡又从 0 开始 | 复算 A7：交替 3 轮共 6 次崩，两卡各 `fail=2 ARMED`；第 7/8 次 `refuse=fuse`；C 卡 HOOKED。README 已承认跨卡不共享（`README.md:104-105`），但没有量化"3N" | 中 |
| **8** ★ | ARMED 写成功但刷 cache 没落盘（FAT 缓存）就崩 → 下次读旧 `stage=2,fail=0` → 熔断完全不生效 | **未证（真机最可能失效）**：unicorn 证明"若读到旧记录，状态机就是 fail=0 → HOOKED"；代码没有任何东西能证明落盘 | 复算 A8：旧 `READY/fail=0` 下 6 次"arm+崩"（把 ARMED 写模型化为丢失）→ 第 7 飞仍 `fail=0 HOOKED`。`p_file_write` 忽略 `fs_close` 返回（`plat_gx9.c:53-60`）；`gx9.h` 无 `fs_sync`；回读走同一 FS（`fuse.c:107-114`）。固件 `fs_close=0x04209BDC → 0x04209BC0 → 0x04178836`，后段进入 RTOS/FAT 调用（0x41b1dac / 0x41d90f8 / 0x41bb530 / 0x41b4c74），**静态读不出"是否刷到 SD 介质"** | **致命（未证）** |
| **3b** | （加测）写失败**已被回读抓到**，但旧记录被 truncate 毁掉 | **没拦住（副作用）**：当飞正确 REFUSE、零固件写；但好卡变 0 B；**下一飞 CORRUPT→fail=3→永久 REFUSED** | 复算 A3b：好卡 `READY` → 第 2 飞 drop 第 1 次写 → `REFUSE fuse`、卡 0 B → 第 3 飞 `stage=3 fail=3` → 第 4 飞仍拒绝 | 高 |
| **3c** | （加测）READY 写失败：文档说"下次记一次失败"，实际呢？ | **没拦住（文档错误）**：READY 写打开已 truncate，写失败后卡 0 B；当飞日志仍 `stage=2`（假象）；**下一飞直接 fail=3 永久熔断** | 复算 A3c：drop 第 2 次写 → 当飞 `HOOKED`、`composed=1`、卡 0 B、日志 `stage=2 fail=0`；下一飞 `REFUSE fail=3`。与 `README.md:358`/报告 278 行"下次多记一次失败"不符 | 高 |
| **9** | （加测）`fuse_arm` **之前**的崩溃/挂死（`payload_verify`/`init_mem`/`ui_init`/`cfg_load`/`gate_eval`/`rec_load`） | **没拦住**：全新卡在 `idgate_check` 连崩 5 次，卡上**没有** `GX9BOOT.RUN`；`READY` 卡在 `rec_load` 连崩 5 次，文件逐字节不变 | 复算 A9。代码顺序：`gate_eval`/`rec_load` 全在 `fuse_arm` 之前（`navanav.c:2341-2424` vs `2447`）。README §8 的"IDGATE 取指异常 → 重启 → ARMED 记一次失败"**不成立**：那时 ARMED 还没写 | 高 |
| **10** | （加测）卡上 CFG 写 `FUSE=0`，一行关掉熔断 | **没拦住**：熔断已触发的卡，改 `FUSE=0` 后 HOOKED、照常装钩；文件逐字节冻结；改回 1 又拒绝 | 复算 A10。`cfg.fuse` 解析在 `navanav.c:2154-2157`；`gate_eval`/`fuse_arm` 都以它为门（`2233-2246`、`2447`）。设计上的逃生门，但制卡工具/复制的旧 CFG 都可能带 0 | 低 |
| **11** | （加测）`fs_read` 返回 `0x8000xxxx` 时 `p_file_read()<0` 被当成"新卡" | **部分**：持续读错误被 ARM 回读兜住（REFUSE）；**一次瞬时读错误就把已触发的熔断清成 fail=0/READY**；SAFE 的 1 B 读错误会让"急停"文件被忽略 | 复算 A11：`REFUSED/fail=3` + 只错第一次读 → HOOKED、文件变 `READY/fail=0`；SAFE 文件 + 读错误 → HOOKED、`arm_calls=1`。`fuse.c:135-139`；`fuse_card_file_present()`（`fuse.c:205-212`）同一个坑 | 中 |
| **12** | （加测）崩一次、好一次，交替进行 | **没拦住**：4 次崩溃之间各夹 1 次成功 → 崩的那飞卡上全是 `ARMED/fail=0`，熔断从未触发 | 复算 A12。`READY` 清零（`fuse.c:158-159`）；成功判据只是"第一帧 compose" | 中低 |
| **13** | （加测）第一帧 READY **之后**才崩（按键路径/后续 hook） | **没拦住**：正常飞到 `log_entry`（`fuse_ready` 之后）才崩，卡上已是 `READY/fail=0`；下一飞 HOOKED、`fail=0` | 复算 A13。`fuse_ready()` 在 `navanav.c:2563`；之后没有任何计数写 | 中低 |

★ = 任务书 8 条必答攻击。

**计数：完全拦住 2 条（#5、#6）；部分 3 条（#1、#3、#11）；没拦住 9 条（#2、#3b、#3c、#4、#7、#9、#10、#12、#13）；未证 1 条（#8）。**

---

## 3. 逐条复算（关键观察值）

> 以下数字全部来自 `out/redteam-fuse/results.txt`；每个场景的 `checks` 数来自 `results.json`，整轮共 92 次真实 `entry()`。

### A1 计数绕过：CRC 只防手滑（12 checks）

- 3 次 `compose` 崩溃：卡上依次 `boot=1 fail=0 ARMED`、`boot=2 fail=1 ARMED`、`boot=3 fail=2 ARMED`；第 4 飞 `REFUSE refuse=fuse why=0x31 stage=3 fail=3 boot=4`。
- 只把 `stage` 字节改成 2、CRC 不动 → `REFUSE`（CORRUPT）。只把 `fail` 改成 0、CRC 不动 → `REFUSE`。
- `N.fuse_pack(boot=4, fail=0, stage=READY, seq=100)` → **HOOKED**，`compose=1`、`funnel` 被改，文件 `READY/fail=0`，`seq=102`。
- **判定**：CRC 是"完整性"不是"真实性"；能写卡的人（或 `mk_cards_navv15.py` 的 `fuse_bytes()`）都能重算。README §2.3 自己把"改小 `fail_count` + 重算 CRC"写成恢复手段（`README.md:109-110`）。

### A2 CRC 重放：64 B 快照 = 完全绕过（5 checks）

- 正常一飞：`READY/fail=0/boot=1/seq=2`，快照保存。
- 3 次崩后第 4 飞 `refuse=fuse`（`stage=3 fail=3 boot=4`）。
- 写回 64 B 快照 → **HOOKED**；新文件 `boot=2 fail=0 stage=2 seq=4`，`funnel` 被改。
- **判定**：`boot`/`seq` 只是数据，没有任何"回滚检测"；熔断无法区分"崩 3 次后恢复"与"全新卡"。

### A3 撕裂写：一次掉电 → 永久拒绝（10 checks）

4 种"写了一半"的形态，全部得到：

```
verdict=REFUSE refuse=fuse why=0x31 stage=3 fail=3
file: boot=1 fail=3 stage=REFUSED seq=1, CRC 自洽
```

之后连开 3 次仍是 `REFUSE/fuse/stage=3/fail=3`；**只有**删掉文件 → `HOOKED`。`fuse.c:140-145` 把"存在但不可用"直接置 `fail=3`，`gate_eval` 再写 `stage=3`（`navanav.c:2256-2261`），把一次事故固化成终态。

### A3b "我已经检测到写失败并拒绝了"——但这会毁掉旧记录（6 checks）

```
好卡 READY/fail=0
→ 第 2 飞：drop 第 1 次 ARM 写
   verdict=REFUSE refuse=fuse（当飞零固件写，正确）
   fuse_file() == b""（旧的 READY 已被 truncate）
→ 第 3 飞：0 B → CORRUPT → fail=3 → REFUSE，写 stage=3
→ 第 4 飞：仍 REFUSE
```

**这是 A3 的更坏版本**：不需要掉电，只需要一次"open 成功、write 失败"（满盘/坏 FAT/瞬时 I/O），代码自己会把它变成永久锁死。根因是 `p_file_write` 先 truncate 唯一副本（`plat_gx9.c:56`），`fuse_write()` 的回读只能保护"当飞不装钩"，保护不了"旧状态还在"。

### A3c READY 写失败：文档说"下次多记一次失败"，实测是永久熔断（5 checks）

```
第 1 飞：ARMED 成功 → install → compose=1 → READY 写失败（第 2 次写 drop）
         verdict=HOOKED，日志 stage=2 fail=0（内存值）
         卡上：0 B（READY 写打开时已 truncate）
第 2 飞：0 B → CORRUPT → fail=3 → REFUSE，写 stage=3
```

`navanav.c:2557-2562` 的注释和 `README.md:358`、`reports/navv15-2026-12-09.md:278` 都说"READY 写失败不拒绝当飞，代价是下次多记一次失败"；**实测不成立**：因为 `p_file_write` 的 truncate 已经把 ARMED 一起抹掉，下一次看到的是损坏文件，直接判 3 次。日志还会显示 `stage=2`，与卡上的 0 B 不一致。

### A4 `DRAW=0`：合法配置，零崩溃自锁（5 checks）

| 飞 | verdict | composed | stage（卡） | fail（卡） | funnel 已改 |
|---|---|---|---|---|---|
| 1 | HOOKED | 0 | 1 | 0 | 是 |
| 2 | HOOKED | 0 | 1 | 1 | 是 |
| 3 | HOOKED | 0 | 1 | 2 | 是 |
| 4 | **REFUSE fuse** | 0 | 3 | 3 | 否 |

`fuse_ready()` 只在 `if (cfg.draw)` 内（`navanav.c:2542-2563`）。**这不是攻击者，是用户自己的配置**：前 3 飞都正常装钩；第 4 飞开始载荷完全不工作，屏幕上没有任何提示。

### A5 IDGATE 交互：拦住，但日志有歧义（8 checks）

- `READY/fail=0` + 坏机型串：连开 5 次全是 `refuse=idgate why=0x34`；`fuse_file()` 逐字节不变；`stage` 日志恒为 2（文件旧值）；`fuse_arm` 0 次。
- `ARMED/fail=0` + 坏串：连开 5 次日志都是 `fail=1 stage=1`，但**每次都是从文件的 fail=0 重算**，文件一直 `ARMED/fail=0`；没有任何写盘。
- 身份修好后第一次开机（`compose` 崩）：`ARMED/fail=1` —— 那次旧崩溃只补记 1 次，不是 3 次。
- **判定**：**一次身份不符不会永久拒绝**，也不会写 `stage=3`。之前担心的"同一个 ARMED 被逐飞重复计费"**不成立**（`fail++` 只在内存）。真正的坑是日志：`stage=` 是文件旧值、`fail=` 是"这次差点记上的数"，不是卡上的值。

### A6 SAFE 优先级：拦住，且没有白写 ARMED（6 checks）

- `ARMED/fail=2` + `GX9SAFE.TXT`：`refuse=safefile why=0x32`，`stage=4 boot=10 fail=3`，`seq=10`（+1），`fuse_write_n=1`，`arm_calls=0`。
- 删掉 SAFE 再开：`refuse=fuse`（因为 SAFE 把 fail=3 保留下来了）。
- **判定**：顺序正确（`gate_eval` 先 `fuse_probe` 再 SAFE，`navanav.c:2243-2253`），不存在"先写 ARMED 才发现 SAFE"。副作用：用 SAFE 躲过熔断后，一删 SAFE 就立刻被熔断挡住——这是"保留证据"的代价，需在 README 里讲清。

### A7 多卡：崩溃预算 = 3 × 卡数（3 checks）

```
轮 1: A fail=0 boot=1 | B fail=0 boot=1
轮 2: A fail=1 boot=2 | B fail=1 boot=2
轮 3: A fail=2 boot=3 | B fail=2 boot=3
第 7/8 飞: A、B 各 refuse=fuse（总崩溃 6 次）
全新 C 卡: HOOKED
```

不是"永远不触发"，但**N 张卡 = 3N 次崩溃机会**；对"用户有两张卡"这个真实场景，保护被线性稀释。

### A8 时间/顺序：真机最可能失效的一条（6 checks）

**模型**：`fuse_arm()` 写 ARMED → 相机在 install/首帧期间掉电 → 若这次 64 B 写没有真正落到介质，下一次开机读到的还是上一飞的 `READY/fail=0`。复算把"丢失"显式模型化：每次都把旧 `READY` 喂给下一飞。

```
第 1..6 飞: 每飞都 arm + 崩，但下一飞读到的仍是 READY/fail=0
第 7 飞:    fail=0 → HOOKED
```

**代码事实**（这些不是猜测，是源码）：

1. `p_file_write()`：`fs_open(&f, path, 1, 1)`（truncate）→ `fs_write` → `fs_close(&f)` → `return n;`
   **`fs_close` 的返回值被丢弃**（`plat_gx9.c:58`）。如果 close 失败，调用者仍以为写成功。
2. `gx9.h:11-16` 只有 `fs_open/fs_read/fs_write/fs_close`，**没有 `fs_sync/fs_flush`**。`fuse.c:9-12` 的注释也承认"the close is the fsync this card filesystem has to offer"——这是**假设**，不是 API 保证。
3. `fuse_write()` 的"回读"是 `p_file_read(FUSE_PATH, got, 64)`（`fuse.c:110`），走**同一个 FS**。它能证明"FS 缓存里读得到"，不能证明"掉电后还在"。
4. 固件里的 `fs_close`（0x04209BDC）不是空函数：`ldrb r1,[r0,#4]; cbz; bl 0x04209BC0; return 0`；0x04209BC0 再 `bl 0x04178836`（f_close 形状），后者调用 0x41b1dac / 0x41d90f8 / 0x41bb530 / 0x41b4c74（RTOS/FAT 层）。**但静态反汇编不能证明它把数据刷到了 SD 介质**；SD 卡自身的写缓存还可能吞掉一次 flush。
5. 唯一的"防丢"是回读；回读和写之间没有屏障，也没有第二份拷贝。

**判定**：**未证**。如果 `fs_close` 真的等价于 fsync，A8 不成立；如果不是，A8 让熔断在最需要的场景（掉电/死机）**完全失效**，而且是静默失效——用户不会看到任何错误，下一次开机照常装钩。这正是任务书说的"真机上最可能失效的一条"。**在拿到真机掉电测试之前，不能把这条从风险清单里划掉。**

### A9 装钩前的崩溃：熔断窗口外，一次都不计（4 checks）

- 全新卡，在 `idgate_check` 处连崩 5 次：`fuse_file() is None`（卡上根本没有 `GX9BOOT.RUN`）；同卡再正常开 → HOOKED、`boot=1`。
- `READY` 卡，在 `rec_load` 处连崩 5 次：文件逐字节不变，`fail` 仍 0。
- 对照组：同一个 `READY` 卡，在 `compose`（`fuse_arm` 之后）崩 → 留下 `ARMED/fail=0`。

**为什么**：`fuse_arm()` 在 `navanav.c:2447`，而 `gate_eval`（2341）、`settle`/`rec_load`（2408-2424）都在它之前。`fuse_probe()` 的 `fail++` 只在内存（156-160），**没有任何写盘**；下一次开机又从文件的旧 `fail` 重算。因此 `[payload_verify, fuse_arm)` 里的任何崩溃/挂死都不会被计数。

**README §8 的错误**（`README.md:363-364`）："IDGATE 固定地址读取……在别的机型上可能直接取指异常——那也是 fail-closed（异常 → 相机重启 → ARMED 被记一次失败）"。**不成立**：异常发生在 `idgate_check`，那时 `fuse_arm` 还没执行；卡上留下的是上一飞的状态（通常是 `READY`），下一飞读 `READY` → `fail=0`，再异常，永远循环。只有上一飞恰好留下 `ARMED` 时才会"看起来记一次"，但那也不是这次异常记的。

### A10 `FUSE=0`：一行文本关掉熔断（4 checks）

- 先让熔断触发（`stage=3 fail=3`）；同一张卡，CFG 改成 `FUSE=0` → **HOOKED**，照常装钩；熔断文件逐字节不动；改回 `FUSE=1` → 立刻又 `refuse=fuse`。
- **判定**：这是设计上的手动逃生门，不算漏洞；但它意味着"安全感"依赖于用户不碰这一行。制卡工具/从旧卡复制的 CFG 都可能带 `FUSE=0`。

### A11 读错误：瞬时错误清零，SAFE 被看丢（4 checks）

- 持续读错误：probe 当新卡，但 ARM 写后的回读也错 → `REFUSE`（这一条是 fail-closed，值得肯定）。
- **只错第一次读**：旧 `REFUSED/fail=3` 被当新卡 → **HOOKED**；文件被覆盖成 `READY/fail=0`。一次瞬时读错误 = 熔断清零。
- SAFE 文件存在、唯一一次 1 B 读出错 → `fuse_card_file_present=0` → SAFE 被忽略、`arm_calls=1`、HOOKED。
- **根因**：`fuse.c:136-139` 把 `p_file_read()<0` 一律当 `FRESH`；而 `p_file_read()` 对 `fs_open` 失败和 `fs_read` 返回 `0x8000xxxx` 都返回负数（`gx9.h:14`）。"没有文件"与"读不出来"被混为一谈。

### A12 间歇崩溃：成功一次就清零（2 checks）

```
崩 → 好 → 崩 → 好 → 崩 → 好 → 崩
4 次崩溃，崩的那飞卡上 fail 全是 0；熔断从未触发
```

按"连续失败"计数，穿插一次成功就清零。对**确定性**的崩溃循环有效；对 race/温度/时序这类"一半概率崩"的故障几乎不设防。

### A13 第一帧之后的崩溃：永远不计数（3 checks）

- 正常飞，在 `log_entry`（`fuse_ready` 之后）才崩：卡上 `READY/fail=0`。
- 下一飞：HOOKED、`fail=0`。
- **判定**：成功判据是"第一帧 compose 出来"；之后崩多少次都清零。对"开机正常、按键后挂死"这类故障，熔断不设防。它不是"相机稳定性熔断"，是"装钩/首帧窗口熔断"。

---

## 4. 最坏路径：熔断什么时候会完全失效

### 4.1 真机最可能失效：ARMED 的 64 B 没有可证明的 fsync（A8）

把整条链拆开看，熔断的承诺是：

> "只要 `fuse_arm()` 返回 OK，这张卡就真的记住了这次飞行要装钩。"

但这个"OK"只等于：

```
fs_open(truncate) == 0
fs_write(...) == 64
fs_close(...)          // 返回值被丢弃
fs_open(read) == 0
fs_read(...) == 64
memcmp(64 B) == 0
```

其中**没有一步保证"掉电后还在"**：

- `fs_close` 是唯一的 flush 机会，但 `p_file_write` 不看它的返回值；
- `gx9.h` 没有 `fs_sync`；
- 回读走同一个 FS 缓存；
- FAT 的目录项/簇链更新本身就不是原子的，写 64 B 至少涉及"数据 + 目录项"两次介质写；
- SD 卡还有自己的写缓存，`CMD` 层的 flush 也可能被卡忽略（劣质卡/仿卡）。

**如果这条假设不成立，A8 的后果是**：崩溃一次 → 卡上仍是 `READY/fail=0` → 下一次开机 `fail=0` → 照常装钩 → 再崩……**无限循环，熔断一次都不触发**。这就是"在该救命的场景下失效"。

unicorn 无法证明真机的 flush 语义，所以这条只能标 **未证**；但代码里没有任何东西能让它成立，测试套件也没有真机掉电矩阵（`reports/navv15-2026-12-09.md:275-276` 自己承认"真机 FAT 的读/写/回读时序与可靠性未证"）。

### 4.2 已经证明的窗口外失效（A9 + A13 + A12）

```
payload_verify ─ init_mem ─ ui_init ─ cfg_load ─ gate_eval ─ settle/wait ─ rec_load
     │            │          │          │            │            │
     └────────────┴──────────┴──────────┴────────────┴────────────┴── 全都不计数
                                                              fuse_arm
                                                                 │
                                                              install
                                                                 │
                                                              compose
                                                                 │
                                                             fuse_ready
                                                                 │
                                                          log_entry / 后续 ── 也不计数
```

- 窗口**前**：`gate_eval` 的固定地址读（IDGATE）在别的机型可能取指异常；`cfg_load`/`rec_load` 可能被坏卡/慢显示卡住；`ui_init`/`nav_store_load` 是纯 RAM/卡读，但也可能挂。这些都会让"每次开机都原样重来"，熔断永远不触发。
- 窗口**后**：第一帧成功即清零；之后按键路径/后续 hook 崩多少次都不计。
- **间歇**：成功一次就清零。

所以它只对"**每次都在 install→first-frame 之间确定性崩溃**"这一种形态有效。这是它唯一真正兑现的承诺。

### 4.3 一次写失败就永久锁死（A3b/A3c）

这是另一个方向的事故：不是"熔断不生效"，而是"熔断过度生效"。

```
唯一副本 A:\GX9BOOT.RUN（64 B）
        │
        ├─ 写模式 open：truncate → 旧记录立刻消失
        ├─ fs_write 失败/掉电 → 0 B 或半截
        ├─ 回读失败 → 当飞 REFUSE（正确，零固件写）
        └─ 下一飞：0 B → CORRUPT → fail=3 → 写 stage=3 → 永久 REFUSED
```

`fuse_write()` 的注释说"the read-back is not paranoia"（`fuse.c:107-109`），但它保护的是"当飞不要装钩"，**不能保护旧记录**。A3c 更糟：第一飞其实成功（composed=1，第一帧已画），只是 READY 写失败；第二飞开始永久熔断，用户会以为"第一次能用，第二次就坏了"。

---

## 5. "它给的安全感是假的"——哪部分真、哪部分假

**真的部分**（应该保留）：

- `install()` 前 `fuse_arm()` + 64 B 回读 + 失败拒绝：装钩窗口的 fail-closed 是真的。
- `gate_eval` 在 `install()` 之前、拒绝零固件写：结构上成立（原套件的整区域 store 审计 494/0）。
- 损坏文件按 fail=3、拒绝时不装钩：方向正确（虽然代价过大）。
- SAFE > FUSE > IDGATE 的优先级、SAFE 不丢计数：正确。
- IDGATE 拒绝不写卡、不永久拒绝：正确。
- `FUSE=0 SAFE=0 IDGATE=0` 与 navv14 等价：原套件 77 条 + 本次复跑通过。

**假的部分**（必须写进 README/交付说明）：

1. **"崩溃熔断"这个名字承诺了全局，实际只覆盖 `[fuse_arm, fuse_ready)`。** 窗口外的崩溃（A9/A13）一次都不计。
2. **"fail-closed"只对当飞成立。** 写失败会毁掉唯一旧记录，把一次 I/O 事故升级成永久锁死（A3b/A3c）。
3. **"3 次失败"的"失败"不是崩溃次数，是"卡上留下的 ARMED 记录数"。** 间歇崩溃、成功一次、IDGATE 拒绝期间都不累积（A5/A12）。
4. **"文件损坏 = 3 次失败"把"一次掉电"与"三次真崩溃"合并。** 没有备份槽、没有自动降级、没有"一次免费损坏"（A3）。
5. **"CRC"只防意外，不防人为。** 重算 CRC 或恢复快照即可重置（A1/A2）；这不是漏洞，但不能当"防篡改"宣传。
6. **"换卡清零"不是"永远不触发"，是 3N。** 多卡场景的保护被线性稀释（A7）。
7. **"DRAW=0 不写 READY"不是"保守"，是自锁。** 合法配置、零崩溃，3 次开机后永久拒绝（A4）。
8. **"读错误 = 没有文件"是 fail-open。** 一次瞬时读错误就把熔断清零；SAFE 也会被看丢（A11）。

一句话：**它保护的是"装钩后到第一帧之间的确定性崩溃循环"，不是"相机不会被载荷搞坏"。** 把后者当前者宣传，就是"假的安全感"。

---

## 6. 改法建议（按优先级，具体到函数/顺序/字段）

### P0：让 64 B 记录在写失败/掉电下仍然可信

1. **A/B 双槽，永不 truncate 活动槽。**
   - 文件扩到 128 B：槽 0 `+0x00`、槽 1 `+0x40`，各 64 B；每个槽有 `magic/ver/boot/fail/stage/seq/crc`，`seq` 单调递增。
   - 写：读两槽 → 取 `seq` 最大的有效槽为"当前" → 写**另一个**槽（不 truncate 整个文件）→ 回读 → 成功后才认。
   - 读：两槽都校验，取最大 `seq`；一个坏用另一个。这样 A3/A3b/A3c 的"0 B → fail=3"不会发生（永远有一个旧槽可用）。**但它修不了 A8**：如果 ARMED 那次写本身丢了，两个槽都还是旧 READY，下一次开机照样 fail=0；A8 只能靠 fsync/两次独立写/真机验证。
   - 代价：文件从 64 B 变 128 B；`fuse.c` 的 `fuse_pack/valid/probe/write` 都要改；`test_navv15_gate.py` 的 `FUSE_LAYOUT` 要同步。
2. **如果 FS 支持 rename：写 `GX9BOOT.NEW` → 回读 → `fs_remove` 旧文件 → `rename`。** 但 `gx9.h` 没有 `fs_rename`，所以双槽是更现实的方案。
3. **`p_file_write()` 检查 `fs_close()` 的返回值**（`plat_gx9.c:58`）：`int rc = fs_close(&f); if (rc) return rc;`。这是最低成本的一行，至少让"close 失败"不再被当成成功。
4. **`fuse_probe()` 区分"没有文件"与"读错误"**：给 `p_file_read()` 加一个明确的错误码（例如 `-2` = open 失败，`-3` = read 失败），`fuse_probe` 对"存在但读失败"走 **CORRUPT/fail-closed**，不要走 FRESH（`fuse.c:136-139`）。
5. **`fuse_card_file_present()` 对读错误按"存在"处理**（fail-safe），或直接返回 `-1` 让调用者拒绝（`fuse.c:205-212`）。

### P0：把"窗口"扩到整个 entry

有两种可选顺序，任选其一：

- **方案 A（最小改动，推荐）**：把 `fuse_arm()` 从 `install()` 前一行**上移到 `gate_eval()` 之后、`settle` 之前**；在"干净的拒绝"路径（SAFE/IDGATE/rec_load 失败）写 `stage=NONE`（保留 `fail`，不增）作为 disarm。这样：
  - 任何在 `cfg_load` 之后的崩溃/挂死都会被计数；
  - 正常拒绝不会白记失败；
  - 代价是每次开机多一次 64 B 写（或只在 `boot % N` 时写）。
- **方案 B（更彻底）**：在 `entry()` 最开头（`payload_verify` 之后、`init_mem` 之前）写一个 `BOOT` 标记（`stage=ARMED`、`fail` 不变），正常拒绝时写 `stage=NONE`，成功时写 `READY`。这样连 `ui_init`/`cfg_load` 的崩溃都能覆盖。需要一个新的 `stage` 语义（`BOOT`），但字段不用加。
- **不要**为了省一次写而把 ARMED 留在 `install()` 前一行：那就是现在的 A9。

### P1：修 `DRAW=0` 自锁（A4）

- 二选一：
  - `fuse_ready()` 的判据改成"`install()` 成功且 `ui_install()` 成功（或 `cfg.draw==0`）"，即 `DRAW=0` 也写 READY；日志用 `composed=0` 区分"没画帧"。
  - 或者在 `cfg_load` 里拒绝 `DRAW=0 && FUSE=1` 的组合（`FUSE` 强制 0，并打一条日志），让用户显式选择"不要熔断"。
- 无论哪种，README §8 的"保守、刻意"要改成"**会自锁，必须配 FUSE=0**"，否则就是文档误导。

### P1：把"失败"定义为可累积的事件，而不是"卡上的 ARMED 数"

- 目前 `fail++` 只在 `fuse_probe` 内存里，只有后续 `fuse_arm/ready/force` 才落盘。IDGATE 拒绝期间计数冻结（A5），窗口外崩溃不计数（A9）。
- 建议：引入 `boot_marker`/`disarm` 两阶段（见上），并让 `fuse_probe` 在"上一次是 ARMED 且本次 flight 是干净拒绝"时写 `stage=NONE + fail 不变`，把"这次没装"与"这次崩了"分开。
- 若不想加写：至少在日志里加 `prev_stage=` 和 `persisted_fail=`，让用户/支持能区分"日志 fail"与"卡上 fail"（A5 的歧义）。

### P2：成功判据与恢复

- **成功判据**：`READY` 之后再加一个 `CLEAN`（在释放/正常退出时写），只有 `CLEAN` 才 `fail=0`；`READY` 只表示"第一帧出来了"，不表示"这次飞行成功"。这样 A13（首帧后崩）会被下一次开机计一次失败。代价：正常使用也会多一次写。
- **恢复**：在载荷里加一个"长按某键删除 `GX9BOOT.RUN`"的恢复路径（或至少让日志/屏幕提示"删卡上文件"）。现在恢复必须靠 PC；现场用户没有读卡器就锁死。
- **多卡**：文档明确"3N 次"，或在相机内部 NVRAM 存一个跨卡计数（写入 EEPROM 风险更高，需评估）。

### P2：测试套件补洞

现有 `test_navv15_gate.py` 的 G6 只验证"当飞拒绝"，没有用**写失败后的空文件**再飞一次；G7 没有覆盖 READY 写失败；没有 `DRAW=0` 的第 4 飞；没有"pre-arm 崩溃"；没有"瞬时读错误"；没有"成功一飞再崩"的交替。建议把本报告的 A3b/A3c/A4/A9/A11/A12/A13 抄进套件（可以直接用 `out/redteam-fuse/rt_fuse.py` 的探针）。

### P2：真机验证（不可省）

- **掉电矩阵**：在 ARMED 写、READY 写、stage_force 写三个点各断电 100 次，检查卡上文件的长度/CRC/`boot/fail/stage`。
- **满盘/写保护/拔卡**：分别测"open 失败"与"write 失败"两种；重点看旧记录是否还在。
- **不同卡**：至少 3 种 SD 卡（含劣质卡），因为 flush 行为可能不同。
- 只有这一组数据能回答 A8；在此之前，README 应把"熔断保证"降级为"在已验证的卡/固件组合上"。

---

## 7. 用户在真机上第一次用 navv15 时，最可能怎么把自己卡死

**按概率排序：**

### 第 1 名：一次不完整的 64 B 写 → 下一次开机永久拒绝（A3/A3b/A3c）

这是最可能、也最隐蔽的路径。它不需要"崩三次"，只需要**一次**：

- 第一次开机，payload 在 `install()` 前写 `ARMED`；就在这次写盘的窗口里，用户拔电池/拔卡/相机休眠/没电；或卡满/坏 FAT 让 `fs_write` 失败。
- 卡上留下 **0 B 或半截** 的 `A:\GX9BOOT.RUN`。
- 下一次开机：`fuse_probe` 看到 0 B → CORRUPT → `fail=3` → 写 `stage=3` → **从此每次开机都 `refuse=fuse`**。
- 屏幕表现：和没插卡一样（走原厂路径）。用户以为"载荷没生效/卡坏了"，不知道要删一个文件。
- 更坏的是 **A3c**：第一飞其实成功（composed=1，第一帧已画），只是 READY 写失败（卡满）；第二飞开始永久熔断——用户会以为"第一次能用，第二次就坏了"。
- **为什么这是第 1 名**：它不需要用户做错任何操作，只需要一次 I/O 事故；而代码自己会把这次事故固化成终态。现场没有读卡器/电脑的用户，等于被锁死。

### 第 2 名：`DRAW=0` 的配置 → 正常开关机 3 次自锁（A4）

- 用户为了"不要菜单挡住画面/只要后台钩子"把 CFG 写成 `DRAW=0`（这是一个文档里的合法选项）。
- 第 1 次开机：装钩成功、`composed=0`、卡上 `ARMED/fail=0`。
- 第 2、3 次：同上，`fail=1/2`。
- 第 4 次：`refuse=fuse`，载荷完全不工作。**零崩溃、零掉电**。
- 用户完全看不出原因：前 3 次是"正常"的（钩子确实装上了），第 4 次开始突然不装。只有读卡上的 `GX9BOOT.RUN` 才知道 `fail=3`。

### 第 3 名：在 install→第一帧的窗口里连续 3 次快速断电

- 注意：`settle=3000 ms` + `rec_load` 等待最多 10000 ms 都在 `fuse_arm()` **之前**；用户在这段"黑屏/没反应"的时间里关机**不会**计数（A9）。真正会计数的是 `install()` 到 `compose()` 之间（菜单出现前的最后一小段）以及写 ARMED/READY 的那一刻。
- 如果用户看到画面闪一下/卡住，以为死机，连续 3 次拔电池，且每次都恰好落在那个窗口，就会触发熔断。概率比第 1/2 名低，但真机上"菜单延迟"会诱导用户这么做。
- 反过来说：如果载荷在 `settle`/`rec_load` 阶段就挂死（A9），用户无论怎么开关机都不会熔断，也永远看不到菜单——这是另一种"卡死"，只是不是熔断造成的。

### 第 4 名：相机/固件不在 IDGATE 白名单（升级到 1.55、换同系列机型）

- 每次开机都 `refuse=idgate`，载荷一次都不装；卡上 `stage` 保持旧值，`fail` 不增，熔断永远不触发。
- 用户看到的是"完全没反应"，不是"熔断拒绝"。日志里有 `refuse=idgate why=0x33/0x36`，但用户不看日志。
- 这不是熔断锁死，但结果一样：卡上的 navv15 永久不工作，且没有屏幕提示。

### 第 5 名：卡上已经有一个 `fail=3` 的旧 `GX9BOOT.RUN`

- 从旧卡/测试卡复制、或之前触发过熔断后没删；第一次开机就 `refuse=fuse`。
- 这是"预期行为"，但第一次用的用户会以为"新卡坏了"。

**一句话回答**：**第一次用最可能不是"崩三次"，而是"一次写坏了那个 64 B 文件"——下一次开机就被自己的熔断永久拒绝；其次是 `DRAW=0` 配置在三次正常开关机后自锁。两者都没有屏幕提示，恢复都只能靠删卡上的 `A:\GX9BOOT.RUN`。**

---

## 8. 覆盖与未证（查了什么、没查到哪）

### 已覆盖

- 8 条必答攻击全部在真载荷上复算；额外 7 条（A3b/A3c/A9/A10/A11/A12/A13）。
- 状态机的所有分支：FRESH / OK(ARMED/READY/REFUSED/SAFE/NONE) / CORRUPT；fail 阈值；SAFE 优先级；IDGATE 拒绝；写失败（open 失败 / write dropped / 第 N 次写失败）；读错误（持续/一次性）；stage 编辑（CRC 旧/重算）；快照重放；多卡；pre-arm / post-READY 崩溃；DRAW=0；FUSE=0。
- 92 次真实 `entry()`；`results.json` 里每个 check 都有观察值；0 失败。
- 原套件 `test_navv15_gate.py` 494/0 复跑通过（同一 BIN），证明我们的机器与项目自己的机器对得上。
- 固件字节：IDGATE 的版本字/机型串/loader 字来自 `out/gx9_dec/03_program.bin`（`OsdMachine` 映射）；`fs_close` 的反汇编来自同一镜像。

### 未证 / 没查到

- **真机 FAT 的 flush 语义**（A8）：没有硬件、没有掉电测试；`fs_close` 的反汇编只能看到它调用了 RTOS/FAT 层，不能证明刷到 SD 介质。**这是本报告最大的未证点。**
- **真机的 `fs_open(1,1)` 是否真的立即 truncate**：`plat_gx9.c:56` 的注释和项目规则说 truncate；mock 按 truncate 建模。如果真机是"延迟 truncate"，A3b/A3c 的具体形态会变，但"唯一副本没有原子替换"这个根因不变。
- **IDGATE 固定地址在别的机型上是否真的取指异常**：A9 用"在 `idgate_check` 入口停下"模拟，证明的是"窗口外不计数"；没有在第二种机型上跑。
- **并发/多任务同时写卡**：payload 在 `entry()` 是单线程；没有测"另一个任务同时写 FAT"的场景。
- **`fs_close` 在写保护/满盘时的具体返回值**：mock 只模拟 open 失败和 write dropped；没有模拟 close 失败。
- **`FUSE=0` 的真实卡**：只跑了代码路径，没有在真卡上验证。
- **SAFE 文件与"损坏的熔断文件"同时存在**：A6 覆盖的是"有效记录 + SAFE"；损坏 + SAFE 的优先级按代码应报 `safefile`，但没有单独复算（成本低，可补）。
- **`payload_verify` 失败/ trailer 损坏**：不在熔断范围（entry 直接 return 0，无日志），没有展开。
- **不同 SD 卡/固件版本**：全部结论来自同一 BIN + 同一组固件字节。

---

## 9. 复现

```sh
# 1) 红队复算（92 次开机，约 112 秒）
python -B out/redteam-fuse/rt_fuse.py | tee out/redteam-fuse/results.txt
#    -> out/redteam-fuse/results.txt / results.json

# 2) 项目原套件（同一 BIN，494 条）
python -B port/gx9/navv15/test_navv15_gate.py --bin port/gx9/navv15/out/navv15.sealed.bin

# 3) 只看某一条
python -B out/redteam-fuse/rt_fuse.py --section A4
python -B out/redteam-fuse/rt_fuse.py --section A8
```

`rt_fuse.py` 的两个新探针（`drop_fuse_write_at` / `read_error_paths`）只改 mock FS 的返回值，不改载荷；崩溃钩子只停在真实符号入口，不改 BIN。

---

## 附录 A：关键代码行（供复核）

| 主题 | 文件:行 |
|---|---|
| 64 B 布局 / CRC 覆盖范围 | `port/gx9/navv15/fuse.h:17-25`、`fuse.c:68-92` |
| `fuse_write`：truncate 写 + 回读 | `fuse.c:96-117`（写 105，回读 110，比较 112-114） |
| `fuse_probe`：`n<0` → FRESH、CORRUPT、ARMED/READY 记账 | `fuse.c:130-165`（136、140-145、156-160） |
| `fuse_fail_limit_hit` | `fuse.c:167-171` |
| `fuse_arm` / `fuse_ready` | `fuse.c:173-186` |
| 闸门顺序 | `navanav.c:2227-2272`（probe 2243，SAFE 2249，FUSE 2256，IDGATE 2266） |
| settle / rec_load（arm 之前） | `navanav.c:2408-2424` |
| `fuse_arm()` 紧邻 `install()` | `navanav.c:2447-2456` |
| compose + `fuse_ready()`（仅 draw） | `navanav.c:2541-2563` |
| `p_file_read` / `p_file_write` | `plat_gx9.c:45-60`（truncate 56，忽略 close 58） |
| FS API（无 sync） | `sdk/gx9.h:11-16` |
| IDGATE 地址/期望值 | `idgate.h:60-80`、`idgate.c:24-64` |
| README 的 DRAW=0 / 恢复 / 写失败 / IDGATE 取指异常 | `port/gx9/navv15/README.md:99-103`、`109-110`、`130-137`、`358-359`、`363-364` |
| 交付报告的真机未证声明 | `reports/navv15-2026-12-09.md:275-276`、`278-279`、`285-286` |
| 原套件 G2（崩溃循环）/ G6（写失败） | `test_navv15_gate.py:225-254`、`361-396` |
| harness 的 FS mock / FUSE 布局 | `navv15_harness.py:54-103`、`133-160` |

## 附录 B：本报告用到的复算输出

- `out/redteam-fuse/results.txt`：逐条 PASS/FAIL + 观察值（UTF-8）。
- `out/redteam-fuse/results.json`：`{payload{sha256}, boots, checks[], failures}`。
- `out/redteam-fuse/baseline-gate.log`：原套件 494/0。
- `out/redteam-fuse/rt_fuse.py`：复算脚本（可单独跑任一 `--section`）。

**最终判定：8 条必答里 2 条完全拦住（#5、#6）、2 条部分（#1、#3）、3 条没拦住（#2、#4、#7）、1 条未证且最危险（#8）。** 熔断对"装钩→首帧"的确定性崩溃循环有效；对"载荷会把相机搞坏"的整体承诺无效。**它给的安全感，有相当一部分是假的。**
