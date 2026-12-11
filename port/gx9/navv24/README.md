# navv24 — 崩溃熔断搬进 RAM（`loader_status.user[0]/user[1]`），一个字节都不碰 FAT

> 2026-12-11 · 交付目录 `port/gx9/navv24/` · 发布物 `out/GX9LDR_NAVV24.BIN`
> 父版本 navv19（`out/GX9LDR_NAVV19.BIN`，sha256 `c737e1bd…c57273`，只读输入）
> 依据：`reports/brand-sweep-2026-12-11.md` §3.2 / §3.6 建议 1（Luminol，S5）
> 本版报告：`reports/navv24-2026-12-11.md`

---

## 0. 一句话结论

navv15/16/17 三版熔断全部败在**“往 FAT 上原子改写一个小文件”**：这块文件系统没有 fsync、没有
rename，`fs_open(mode=1)` 会截断整个文件，所以任何“小持久计数器”都有一条写坏就永久锁死的方向。

navv24 把状态搬进**启动 stub 自己的 RAM 结构** `loader_status`（`0x03E9F100`，32 B）：

| 偏移 | 字段 | 谁写 | navv24 用途 |
|---|---|---|---|
| `+0x00` | `open_rc` | `loader_gx9.S:109` | stub 的打开结果 |
| `+0x04` | `bytes_read` | `loader_gx9.S:118` | stub 读到的字节数 |
| `+0x08` | `ret` | `loader_gx9.S:142` | payload 返回值 |
| `+0x0C` | `tries` | `loader_gx9.S:96-98` | **每次启动都 +1**（不能当失败计数） |
| `+0x10` | `user[0]` | **navv24 only** | `fail_count` |
| `+0x14` | `user[1]` | **navv24 only** | `boot_ok`（`0x4B4F564E`，字节 `4E 56 4F 4B` = `NVOK`） |
| `+0x18` | `user[2]` | 无人 | 仍空闲 |
| `+0x1C` | `user[3]` | 无人 | 仍空闲 |

**用掉的是 `user[0]` 和 `user[1]` 两个 32 位字**（不是字节：stub 用 32 位存储写这个块，按字节读写
会让另外 24 位不一致）。`user[2]/user[3]` 留给以后。

`RAMFUSE=0`（默认）与 navv19 逐字节等价；`RAMFUSE=1` 的**熔断状态零文件 IO**：新增代码没有
新增任何 `p_file_write` 调用点（源码 + 链接后反汇编 + 运行时 IO 计数三重断言），唯一的卡写入是
成功时把 `bootok=1` 写进 `NOVAHOLD.LOG` 的那一节（§8 最后一条）。

**这条熔断有一个必须先读的边界**：`0x03E9F100` 在 `program` 段里面，三级 loader 每次开机都会把
`program` 段重新装进 RAM。所以“关机再开机”很可能和“拔电池”一样把它清成 00 —— 那样的话，
`fail_count` 跨不过一次重新开机，**这个熔断跨电源周期实际等价于无效**，只在同一次开机内
“换卡 / 重新挂载”时有效。真机未跑；本版把这件事做成可测的 `kept=` 字段（见 §3）。

---

## 1. 为什么是这两个字：`loader_status` 的布局证据

定义只有一处：

- `port/gx9/sdk/gx9.h:19`
  `typedef struct { u32 open_rc, bytes_read, ret, tries, user[4]; } loader_status;  /* 0x3f100 */`
- 地址：`port/gx9/loader_gx9.S:59` `LOADER_STATUS 0x03E9F100`（= 槽 `0x03E9F000` + `0x100`，
  与 GX80 的 `0x3F100` 同一关系）；槽尾 `.org 0x100,0xFF` + `.fill 32,1,0x00` 给出 32 B 的
  初始镜像（`loader_gx9.S:212-213`）。
- 谁写：stub 只写 `+0x00/+0x04/+0x08/+0x0C`（`loader_gx9.S:109/118/142/96-98`）；
  payload 只读 `bytes_read`（`navanav.c:2442` 的 GX9S 自校验）。
- 谁写 `user[]`：**没有**。在 `port/gx9/` 里 grep `user[0]`/`->user` 在 navv24 之前为 0 命中；
  navv19 的静态检查也从未设置它们。`user[4]` 是现成的四个空字。

`tries` 为什么不能用：它在 `fs_open` 之前就 `+1`（`loader_gx9.S:96`），数的是**所有启动**，
包括“卡上没有 GX9LDR.BIN / 文件 CRC 坏”的那几次；拿它当失败计数会在载荷后来变好时误熔断。
`user[0]/user[1]` 是 stub 从不碰的两个字，语义与 Luminol 的 `consecutive_fail` / `boot_ok` 一一对应。

---

## 2. `RAMFUSE=1` 的状态机

`ramfuse.c` 只有 volatile 32 位读写 + `plat_flush()`（`dcache_clean`），**没有任何文件 API**。

```
装钩之前（SAFE、IDGATE 都过了之后；见 §4 的优先级）
    fail = user[0], ok = user[1]
    fail > 0xFF → 夹到 0xFF（野值按“多次失败”处理，fail-closed）
    fail >= 2                → REFUSE：一个钩子都不装        （日志 refuse=ramfuse fail=N）
    ok == NVOK               → fail = 0（上一轮成功过）
    fail++                    （本次尝试号 = 1 或 2）
    user[1] = 0；user[0] = fail；dcache_clean(32 B)          ← 本次“占用”标记
成功（entry() 的倒数第二段：钩子已装 + 首帧已画完）
    user[1] = NVOK；user[0] = 0；dcache_clean(32 B)
```

于是：第 1 次崩（fail=1）→ 第 2 次崩（fail=2）→ **第 3 次插卡零钩子**；成功一次清零；
“拔电池”（这 32 B 读回全 0）也清零 = 手动复位。阈值 2 与 Luminol 的 MAX_FAILS=2 一致。

**成功标记为什么放在“首帧画完”而不是 `install()` 之后**：`install()` 返回 0 只说明站点/stub
字节写进去了；这条熔断要防的恰恰是“钩子在第一帧/第一次交换里跑挂”。如果装完就写 `boot_ok`，
一次挂在 `hook_swap` 里的崩溃会被记成“成功”，计数永远不动。所以标记放在 `entry()` 的底部，
`st.composed = 1u;` 之后（静态检查 C10 钉住这个位置；ramfuse 套件 V4 验证只有 `+0x10/+0x14`
两个地址被写）。

**日志**（只有 `RAMFUSE=1` 的卡才会出现这些字段；`RAMFUSE=0` 的日志与 navv19 逐字节相同）：

```
refuse=ramfuse fail=2 ... ramfuse=1 kept=0 bootok=0        ← 被拒；kept= 是保留探针
ramfuse_paused=1 msg=NOVA paused: 2 crashes. Pull battery to reset.
ramfuse=1 fail=1 kept=0 bootok=0 ... when=install          ← 第 1/2 次尝试，装钩中
ramfuse=1 fail=2 kept=0 bootok=1 ... when=final            ← 成功；RAM 已清成 boot_ok=NVOK/fail=0
```

---

## 3. 关键问题：关机再开机 vs 拔电池，这块 RAM 是什么值

### 3.1 硬证据：这块内容在**闪存镜像里**，不在“没人碰的洞”里

- `0x03E9F100` 在 `program` 段内：运行时基址 `0x03E80000`（`reports/firmware-map-2026-12-09.md`
  §段表：`program` 装载 `+0x03E00000`），段内偏移 **`0x1F100`**。
- `reports/firmware-delta-1.54.md` §结果：解密后的 `program` 明文相对官方只差 4 处，第 2 处是
  `0x03E9F100..0x03E9F11F`（32 B）：**stock = 全 `FF`，我们的 1.54 = 全 `00`**。也就是说 32 B
  的初始值是**镜像内容**，不是运行时才产生的。
- 三级 loader 链（`loader3`，`+0x490` 存 `0x03E80000` 这个 program 链接基址字面量；
  `reports/firmware-map-2026-12-09.md:60`）在每次开机把 `program` 段装进 RAM。

### 3.2 两种情形的推断值

| 事件 | DRAM 是否掉电 | `program` 段是否被重装 | `0x03E9F000..+0x120` 的值 |
|---|---|---|---|
| **同一次开机内换卡/重新挂载** | 否 | 否（挂载回调不重跑 loader3） | **保留**（RAMFUSE 能累计） |
| **关机再开机（软开关）** | 可能保留（自刷新） | **是**（SoC 复位 → boot → loader3 → program） | **被镜像重写 = 00** |
| **拔电池** | 是 | 是 | **00** |

结论：**跨电源周期，`fail_count` 预期是 0；拔电池也一定是 0。** 前者是结构推断（`program` 段
被重装 + 32 B 在镜像里），后者是 DRAM 物理事实 + 同一推断。

> **未证**：真机没有跑过“软开关后读 `0x03E9F100`”。上面是 [D]（由镜像布局机械推导），不是实测。

### 3.3 如果“关机就清零”，这个熔断等价于无效

是这样。跨不过一次重新开机，计数就永远是“本次开机内的第 1/2 次尝试”：崩一次 → 关机/拔电 →
计数回 0 → 再给两次机会。真实的“挂死”几乎都要关机或拔电池才能恢复，所以**这个熔断在真机上
大概率拦不住它要拦的那种循环**。它保留下来的价值只有两条，且都要在真机上先证明：

1. **同一次开机内的重新挂载**：如果 payload 崩溃后相机还活着、卡还能重新挂载（stub 会再跑），
   计数可以跨这次挂载累计；
2. **如果实测 `kept=1`**：说明这块在冷启动后仍然保留，那 §3.2 的推断被推翻，熔断完整有效。

### 3.4 把这件事做成可测的：`kept=`

`kept=` 是**保留探针**，不是策略：成功一次后 `user[1]=NVOK`；下一次进入时如果 `kept=1`，
说明上次成功写的 `boot_ok` 还在（中间没有发生把它清掉的事件，比如关机/拔电）；`kept=0` 说明
被清过。**零额外 RAM、零额外文件。**

真机测法（一次成功飞行 + 一次关机即可）：

1. 插 `GX9卡-navv24-写-最小`（`RAMFUSE=1`），开菜单到出现 `when=final`（日志里应有
   `ramfuse=1 ... bootok=1`）；
2. 用**电源开关**关机，再开机（不拔电池）；
3. 读 `NOVAHOLD.LOG` 的新一节：
   - `kept=1` → RAM 保留，熔断有效；
   - `kept=0` → RAM 被清，**熔断跨重启无效**（本报告 §3.3 的结论成立）。

同一测法把第 2 步换成拔电池 10 秒，就是“拔电池”那一档。

---

## 4. 与 SAFE / IDGATE 的优先级（实测断言）

`gate_eval()` 的顺序是 **SAFE → IDGATE → RAMFUSE**，原因是 RAMFUSE 的门会**改计数器**，而一个
被 SAFE/IDGATE 拒掉的飞行**根本没有尝试装钩**，不能被记成一次崩溃。套件 V7 用三个航班实测：

- `A:\GX9SAFE.TXT` 存在 + 预置 `fail=2` → `refuse=safefile why=0x32`，`fail=2` 原样保留，
  `user[]` 一个字节没动，也不打印 `ramfuse_paused`；
- 站点是野值（`0xDEADBEEF`）+ 预置 `fail=2` → `refuse=idgate why=0x35`，计数器同样不动；
- 两道都过 + `fail=2` → `refuse=ramfuse why=0x3D`，零钩子。

`RAMFUSE=1` 只对 `HOOK=1` 的飞行生效；`HOOK=0` 的纯探针不读不写这两个字（也从不装钩，不需要熔断）。

---

## 5. 与旧熔断方案的对比

| 版本 | 熔断状态放哪 | 需要的原子原语 | 真实的失败方向 |
|---|---|---|---|
| navv15 | 卡上 `GX9BOOT.RUN`，单槽 64 B | `fs_open(mode=1)`+write+close（截断） | 写坏/断电 → 计数器毁掉或永久锁死 |
| navv16 | 卡上双槽 128 B + 追加账本 | 同上 + 追加 | 账本重写被撕裂 → 旧失败被“复活”，健康卡被拒 |
| navv17 | —— 取消 | —— | 该文件系统**没有**能原子改写小文件的原语 |
| **navv24** | **RAM `loader_status.user[0]/[1]`** | **volatile 32 位 store + `dcache_clean`** | 不碰 FAT（熔断状态）；但跨电源周期预期被启动镜像清零（§3） |

这正是 `reports/brand-sweep-2026-12-11.md` §3.2 抽出来的 Luminol 结论：同品牌 S5 把
`S5BootGuard{magic, consecutive_fail, total_boots, last_crc32}` 放在 RAM `0x07202000`，
MAX_FAILS=2 → safe mode，“熔断状态不落 FAT”。我们搬的是**语义**（RAM 计数 + boot_ok + 阈值），
不是它的 1,160 B Stage-1 引导。

---

## 6. 产物与卡

| 产物 | 说明 |
|---|---|
| `out/GX9LDR_NAVV24.BIN` | 封尾版 244,460 B（raw 244,420 + 40 B GX9S 尾），sha256 `a5107607…90611c`，entry `0x00A13008` |
| `out/NOVALANG_NAVV24.BIN` | navv19 语言包逐字节副本（navv24 没有新增界面字符串） |
| `port/gx9/navv24/out/` | 中间件、disasm/nm/size、build-info |
| 桌面 `GX9卡-navv24-写-最小` | `RAMFUSE=1 REAL=1`（其余同 navv19 写-最小） |
| 桌面 `GX9卡-navv24-对照` | `RAMFUSE=0`（其余**每一行相同**，A/B 对照） |

两张卡都带全 6 个键位（`KEY_UP=0x08 KEY_PREV=0x40 KEY_DOWN=0x10 KEY_NEXT=0x20 KEY_SET=0x1000
KEY_BACK=0x480`），并过 `port/gx9/check_card_cfg.py`（exit 0）。两张卡只差 `RAMFUSE=` 一行和它的注释行。

---

## 7. 复算

```sh
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/navv24/build_navv24.sh      # 编译 + 177 静态 + 201 RAM 熔断 + 61 等价 + 继承套件 + 卡

# 单独跑：
python port/gx9/navv24/check_navv24.py --elf port/gx9/navv24/out/navv24.elf \
  --bin port/gx9/navv24/out/navv24.bin --sealed port/gx9/navv24/out/navv24.sealed.bin \
  --nm port/gx9/navv24/out/navanav.nm.txt                                  # 177 checks
python port/gx9/navv24/test_navv24_ramfuse.py \
  --bin port/gx9/navv24/out/navv24.sealed.bin --parent out/GX9LDR_NAVV19.BIN \
  --nm port/gx9/navv24/out/navanav.nm.txt                                  # 201 assertions
python port/gx9/navv24/test_navv24_equiv.py \
  --bin port/gx9/navv24/out/navv24.sealed.bin --parent out/GX9LDR_NAVV19.BIN   # 61 checks
```

---

## 8. 未证 / 边界（明说）

- **真机未跑**。`loader_status` 在真机上的保留行为**未证**；`kept=` 就是为这条准备的探针。
  §3 的结构证据表明“关机即清零”，如果实测 `kept=0`，本熔断跨电源周期等价于无效。
- **屏幕提示不可达**：熔断判定在**任何钩子安装之前**，此刻 payload 没有接管显示，原厂 UI 会
  立刻覆盖。同一句话（`NOVA paused: 2 crashes. Pull battery to reset.`）写进 `NOVAHOLD.LOG`
  的 `msg=` 行；这句话也在 BIN 里，将来若在“已接管之后”判定可直接上屏。
- **`RAMFUSE` 是 CFG 键**：CFG 读不到时会回落到默认 0（= 熔断关）。套件 V10 把这个行为测出来
  并钉住；换卡时请确认 `NOVAHOLD.CFG` 真的在卡根、名字是 8.3。
- **野值**：`user[0]` 若是野值（≥2）会被当作“失败很多次”拒绝，日志夹到 `fail=255`；恢复手段
  是拔电池（清零）。这是 fail-closed，代价是一次拔电。
- **阈值 2 的语义**是“两次崩溃、第三次不装”，与卡面文字一致；它比“崩一次就拒”多给一次机会，
  因为被拒同样要拔电池。
- `port/gx9/check_card_cfg.py` 的 `RANGES` 表加了一行 `RAMFUSE=(0,1)`（纯增量；其它键不变），
  否则共享检查器会把新卡报成“未知键”。
- 与 navv19 相比，`RAMFUSE=1` 的成功路径多写一次 `NOVAHOLD.LOG`（`when=final`，为了把
  `bootok=1` 的证据落盘）；`RAMFUSE=0` 没有这次写，日志与 navv19 逐字节相同。

---

## 9. 本版文件

```
port/gx9/navv24/
├─ ramfuse.c / ramfuse.h       新增：RAM 熔断（布局断言、gate、success、日志句子）
├─ navanav.c                   +RAMFUSE 键、gate（SAFE>IDGATE>RAMFUSE）、success 标记、日志字段
├─ navv24_harness.py           navv19 的机器 + loader_status 跨“启动”携带/清零
├─ test_navv24_ramfuse.py      201 条：7 项验收
├─ test_navv24_equiv.py        61 条：RAMFUSE=0 vs navv19
├─ check_navv24.py             177 条静态检查（navv19 的 128 + C10 的 49）
├─ mk_cards_navv24.py          两张桌面卡 + CFG/封尾/行为校验
├─ build_navv24.sh             一条命令
└─ 其余                        与 navv19 逐字节相同的副本（未改）
```

navv19 及以下、`repo/`、`_todo.json`、`CURRENT.md`、其它卡包、`verify_all.sh` 均未改动；
构建前后对 23 个已发布 BIN 和 navv2..navv19 的源码树做 sha256/manifest 双校验。
