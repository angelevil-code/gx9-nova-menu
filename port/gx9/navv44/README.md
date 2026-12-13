# navv44 — navv43 减去"在挂载回调里睡 4 秒"

> 2026-12-13 · 交付目录 `port/gx9/navv44/` · 发布物 `out/GX9LDR_NAVV44.BIN`（**282 400 B**，
> sha256 `d8a831323eb4bfc8e134588e7ee1aa1e4021d85399bf9d3d289783566cef5326`）
> 基线：**navv43 整目录复制**；navv43 及更早**一个字节都没改**。
> **真机未跑**；完整报告见 `reports/navv44-2026-12-13.md`。

## 这一版只有一处改动

`nav_card_settle()` 是 navv43 P1-2 加的"等卡门"。它的函数体最后一句是

```c
dly_tsk(CARD_SETTLE_MS - el);          /* navv43: 一次睡掉剩下的 4 s */
```

它的**唯一两个调用点**都在 `entry()` 里：`cfg_load()`（第 5108 行）和 LUT 重试块（第 5278 行）。
而 `entry()` 由内核在**卡挂载工作体** `0x0407CF78` 里调用，**持有互斥量 0x19**
（`reports/hotinsert-verify-2026-12-12.md` §2.1/§2.3）。也就是说 navv43 会把那个工作体**整整停 4 秒**。

2026-12-13 那次飞行：`a:\NOVALUT.BIN` 第一次读输掉了挂载竞态（这道门存在的唯一理由），
`entry()` 被停到 t=4000 ms，随后还有设计内的 `dly_tsk(settle_ms=3000)`。相机在 4 秒左右黑一下、
机身动作一下、回到固件界面——按 `PAYLOAD-RULES.md` 第 11 条（"loader3 在 abort 时直接 reset 相机"），
这就是接管卡死的样子。`entry()` 再没返回，所以 `log_entry()`（`when=install`）和 `log_final()`
（`when=final`）都没写，卡上只剩 168 B 的 `when=boot`。

navv44 把那一次长睡换成一个**有界步长**：

```c
left = CARD_SETTLE_MS - el;
if (left > (CARD_SETTLE_MS / 16u)) left = CARD_SETTLE_MS / 16u;   /* navv44: 250 ms, max */
dly_tsk(left);
st.cardsettle_ms = left;
```

等待本身交给调用者**本来就有**的重试循环（CFG 3×200 ms、LUT 10×100 ms），每一轮之间都重新读卡。
挂载工作体**一次最多停 250 ms**；`cardsettle_ms=` 字段名、含义、出现条件全部不变，日志格式一个字节没动。

## 量出来的差别（`bisect_navv44.py`，unicorn 跑真 BIN）

| 场景 | navv42 | navv43 | navv44 |
|---|---|---|---|
| 交付卡就绪（快速路径） | 3000 ms | 3000 ms | 3000 ms |
| 首次 `NOVALUT.BIN` 读失败 | 4000 ms | **8000 ms** | 4250 ms |
| 其中最长的一次 `dly_tsk`（SETTLE 之外） | 0 ms | **4000 ms** | **250 ms** |
| `when=install` | 有 | 有 | 有 |

## 为什么离线套件抓不到

`test_novahold_unicorn.py` 的 `dly_tsk` 桩是 `self.clock += R0`——**阻塞就是一个整数加法**，
没有调度器、没有互斥量、没有看门狗。更糟的是 `test_navv43_p1.py` 把这道门当**特性**断言了：
`cardsettle_ms == "4000"`、`t_entry >= 4000`。门禁在替这个缺陷背书。

`test_navv43_p1.py` **不在 navv44 的门禁里**（它会红，而且应该红）。`test_navv44_install.py`
的 M 组把这件事写成了对照：同一条卡族在 navv43 上真的产生一次 4000 ms `dly_tsk`，navv44 不产生。

## 门禁（一条命令）

```sh
cd port/gx9/navv44 && sh check44.sh
```

| 套件 | 条数 | 量的是什么 |
|---|---|---|
| `bisect_navv44.py` | **57** | 诊断本身：交付卡离线不复现 / 三个 delta 逐个二分 / 门在 entry 里 / 离线为什么看不见 / navv44 已修 |
| `test_navv44_install.py` | **115** | 交付性质：五种卡族都到 `when=install`，**且 `install` 之后一定写得出 `when=final`**（Fn2 硬退、`AWAYLOG=1` 周期汇总、拔卡）；门有界；只改一处（一个 hunk、只重编一个 .o）；navv43 的旧行为被证伪 |
| navv43 原有 8 套（原样跑在 navv44 上） | **1 223** | 活性 131 / AWAY=0 等价 182 / 胶片页 315 / press-hold-OSD 111 / CFG 83 / 三特性合并 225 / 采样器 126 / 胶卷 SET 无 I/O 50 |

## 未证（**真机未跑**）

1. "相机是因为这 4 秒才复位"是**推断**（级别 I）。支撑：时间点（≈4 s = 停睡结束点）、
   以及 navv36 从未把那个工作体停超过设计内的 3000 ms，而 3000 ms 今天还在用。
2. 若下次上机**仍然**死在 `when=install` 之前，那这道门就被排除，下一嫌疑是 navv37 的
   `LUTPRE=1` 在 SETTLE 之前写 section（红队 P1，仍未处理）——这一版**没有**动它。
3. 门的"耐心"退回 navv42 水平（LUT 路径 ~1.25 s、CFG 路径 ~0.85 s）。要安全地拿回 4 s，
   得按红队 §5.4 的形状**在重试循环里**等（250 ms × 20，每一步之间重读卡），那是**两处**改动，
   留给 navv45。
