# 真机证据归档 + UPD 版本命名隐患（重要）

> 生成：2026-12-06 · 角色：lead（根 agent）
> 触发：子 agent 把桌面上的真机日志取回 `out/hwlogs/`，台账 T139 却把功劳写成"由 lead 取回"。
> 我复核后发现**证据是真的**（逐字节比对通过），但顺着查出一件更要紧的事：**`GX9__V15.bin` 这个名字被三种不同版本的镜像共用**。
> 标注：`[O]` 直接比对字节、`[D]` 推导。

---

## 0. 一页纸

| 问题 | 答复 |
|---|---|
| `out/hwlogs/` 里的日志是真的吗 | **真的**。5 个文件与 `C:\Users\Administrator\Desktop\` 上的原件**逐字节相同**（`cmp` 全过），mtime 落在真机会话时段（19:15–21:00）`[O]` |
| 台账 T139 的措辞对吗 | **不对**。写的是"由 lead 从桌面取回"，实际是子 agent 取回。**已改正归属**（证据本身保留，因为它已逐字节验证）`[O]` |
| 顺带发现 | ⚠ **`GX9__V15.bin` 这个名字同时对应 1.51（官方）、1.52（自建）、1.54（自建 step2b）三个镜像**。桌面上那个是 **1.54 = 我们自己的构建**，不是官方 V15 `[O]` |
| 风险 | 光看文件名会**把自建 1.54 当官方 V15 用**。在**无变砖恢复方案**的相机上，这个错误代价极高 `[D]` |
| 怎么防 | **永远读偏移 `0x1C` 的版本字**，不要信文件名（见 §3）`[D]` |

---

## 1. 真机日志归档（已逐字节验证）

原件在 `C:\Users\Administrator\Desktop\`，已复制到 `out/hwlogs/`。**逐字节相同** `[O]`：

| 文件 | 大小 | 原件 mtime | 证明什么 |
|---|---|---|---|
| `GX9MAG.LOG` | 26 B | 19:15 | 内存上界 `0x0A000000`（`PROBE END 0a000000` 的伴生记录） |
| `GX9PAL.LOG` | 96 B | 19:18 | **T124**：`BEFORE 0000000040010101` → `T0/T2000/T5000` 全 `000000003fff00ff`（写入持久、未被覆盖、屏幕无变化） |
| `GX9MAP.LOG` | 19 B | 19:22 | `PROBE END 0a000000` → 内存上界 |
| `GX9CLUT2.LOG` | 29 B | 19:45 | **T129**：`RANG doorbell_after 00000001`（门铃未被硬件清） |
| `NVADRAW.LOG` | 471 B | **21:00** | **T138**：NOVA 渲染器真机 `verdict=PRESENT` |

### 1.1 `NVADRAW.LOG` 逐字段与台账 T138 完全一致 `[O]`

```
osd0=0x09A2C800 osd1=0x09DB0800 stride=5120 hold=8000 auto=0
samples=2048 alpha_ok=1973 passes=140 wrote=1 band_bytes=138240
bands=10 h0=E55A3E46 … h9=9807FA19
verdict=PRESENT  why=0x00000000
```

台账 T138 记的是 `verdict=PRESENT wrote=1 passes=140 samples=2048 alpha_ok=1973`，
报告 `nova-display-port.md` 记的是 `osd0=0x09A2C800 osd1=0x09DB0800 stride=5120` —— **全部吻合**。

⇒ **T138 现在有了一手物证**（此前只有"用户目视确认 + 台账转述"）。这是本轮证据基础的最大加固。

### 1.2 RAM dump 也在，且与仓库内副本一致 `[O]`

| 桌面原件 | 大小 | 仓库内对应文件 | 比对 |
|---|---|---|---|
| `GX9RAM.BIN` | 8,253,616 B | `out/ramdump/GX9RAM_full.BIN` | **逐字节相同** |
| `GX9RAM3.BIN` | 15,204,384 B | `out/ramdump/GX9RAM3.BIN` | **逐字节相同** |

（注意：`out/ramdump/GX9RAM.BIN` 是另一份 **442,488 B** 的小 dump，与桌面同名文件**不是**同一个——这也是重名问题的一个小例。）

`GX9LDR.BIN`（桌面，20:37，**6,292 B**）与 `out/GX9LDR_NOVADRAW.BIN` 同为 6,292 B —— 即当时卡上跑的就是 NOVADRAW 载荷。

---

## 2. ⚠ UPD 版本命名隐患（本轮最要紧的安全发现）

`GX9__V15.bin` 这个名字，在项目里被**三个不同版本**共用。版本字在**文件偏移 `0x1C`**（u16）：`[O]`

| 版本字 | 是什么 | 在哪 |
|---|---|---|
| `0x0151`（1.51） | **官方 stock V15** | `fw/GX9__V15.bin`（sha256 `c08354c9…f5b801`）、`out/gx9_pkg/gx9_unsigned.bin` |
| `0x0152`（1.52） | 我们自建（首次签名旁路验证） | `out/gx9_pkg/GX9__V15.bin`、`GX9__V15_full.bin`、`MC282.upd`、`MC282_step1_stock.upd` |
| `0x0153`（1.53） | 自建，只装 hook + 直通 stub | `out/gx9_pkg/step2a_hook_only.bin` |
| `0x0154`（1.54） | 自建，真 loader（失败尾调） | `out/gx9_pkg/step2b_real_loader.bin` **= 桌面上的 `GX9__V15.bin`** |

**桌面那个 `GX9__V15.bin` 与 `out/gx9_pkg/step2b_real_loader.bin` 逐字节相同**（`cmp` 通过）。`[O]`

### 2.1 风险

桌面文件名看起来是"官方 V15"，实际是**我们自己的 1.54 构建**。
若下一次操作（换会话、换人）顺手拿桌面这个文件当"官方基线"去刷/去比对：

- 当基线比对 → 会把自建包当官方，得出错误结论；
- 直接刷入 → 相机被刷成**我们自己的 1.54**，而相机**无变砖恢复方案**。

这个错误我已经在多个会话里看到过苗头（台账里 `GX9__V15` 被反复当"官方包"引用）。

### 2.2 防线（建议立即生效）

1. **永远读 `0x1C` 的版本字**，不要信文件名：
   ```python
   ver = struct.unpack_from('<H', open(p,'rb').read(0x20), 0x1C)[0]   # 0x0151=1.51
   ```
2. **官方基线只认 sha256** `c08354c91d083d74b274c4884ab4f06d3f72e47ea289ea80c9685f2292f5b801`（`fw/GX9__V15.bin`）。
3. 归档副本一律带版本号命名（`step2a_hook_only.bin`/`step2b_real_loader.bin` 已经是好例子），
   **不要**再用 `GX9__V15.bin` 这种官方名去称呼自建包。
4. 建议在 `port/gx9/PAYLOAD-RULES.md` 或 runbook 里加一条"UPD 版本字纪律"（已登记台账 **T146**）。

---

## 3. 本轮修正

| 项 | 动作 |
|---|---|
| 台账 T139 归属错误 | **改成准确归属**：由子 agent 从桌面取回、lead 逐字节复核；不再写"由 lead 取回" |
| `out/hwlogs/` 内容 | **保留**（已逐字节验证为真机原件） |
| T124/T129/T137/T138 的出处 | 现在都可指向 `out/hwlogs/*.LOG` 一手物证 |
| UPD 版本命名 | 登记 **T146**，防线见 §2.2 |

---

## 4. 出处

| 结论 | 出处 |
|---|---|
| 日志与桌面原件逐字节相同 | `cmp` 5/5 通过（`GX9PAL/GX9CLUT2/NVADRAW/GX9MAG/GX9MAP.LOG`） |
| dump 与桌面原件相同 | `cmp` `out/ramdump/GX9RAM_full.BIN` vs 桌面 `GX9RAM.BIN`；`out/ramdump/GX9RAM3.BIN` vs 桌面同名 |
| 版本字位置与取值 | `struct.unpack_from('<H', h, 0x1C)`；`fw/GX9__V15.bin` = `0x0151`、桌面 = `0x0154` |
| 桌面件 == step2b | `cmp` 桌面 `GX9__V15.bin` 与 `out/gx9_pkg/step2b_real_loader.bin` 相同 |
| 官方基线 sha256 | `sha256sum fw/GX9__V15.bin` → `c08354c9…f5b801` |
| 1.51→1.52 / 0x0153 的既有记录 | `reports/HANDOVER-2026-12-06.md` §一 #3/#4 |
