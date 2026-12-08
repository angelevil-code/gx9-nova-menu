# 下次插相机：30–40 分钟能钉死什么（runbook）

> 前提：相机进 service 模式（**主入口**：`播放 + AF/AE LOCK + →` 开机，保持 3 秒；回退见 §0.2），插 USB，
> Windows 出现 `04da:2370`。**不要**用 `0x70`、不要碰地址 `0x40000000`（这两条让真机冻结过，工具已硬拒绝）。
> §0–§6 的所有动作**只读**；工具 `port/gx9/usb_read.py` 只允许 `0x35`/`0x38`/`0x48`/`0x5C`/`0x75`/`0x9B`，写 opcode 按名字拒绝，
> `0x48` 的写选择子也拒绝。其中 `0x5C`/`0x48` 是我们真机验证过的，`0x9B`/`0x75`/`0x35` **没有**（见 §2），
> `0x38 + area 0x20` 在 GX9 上**已知只会报错**（用来复现错误，不是读路径）。
> **唯一会写相机的是 §7（安装阶段）**，它用另一个工具 `port/gx9/write_route_gx9.py`：默认 `--plan` 不发任何帧，
> `--apply`/`--restore` 必须 `--yes-i-understand`，写入对象是运行中的 RAM（断电即恢复），**不写 flash**。
> 对照表与全部依据：`reports/proto-adopt.md`、`reports/write-route.md`。

---

## 0. 进 service 模式（失败先看这里）

### 0.1 主入口（我们实测有效，GX9）
`播放（PLAYBACK） + AF/AE LOCK + →` 开机，保持约 3 秒。屏幕可能看起来不正常/空白，**这是正常的**
（headless USB 模式，不是菜单）。松手后插 USB，设备管理器出现 `04DA 2370`。

### 0.2 回退入口（机型差异，别当首选）
G97（DC-G97 / MC3241，fw 1.12）的入口是 **`DISP + AF/AE LOCK`**（P 档、卡里至少一张照片、先关机再按住开机）。
它的 README 还写明：`Playback + AF/AE LOCK` 那套再 `按住 Playback + MENU/SET` 并**左点 ×2** 只会进
**CAMERA INFO**（快门数/错误日志）诊断页，**完全不出 USB**。两者的差别就是 `→` 这一下。

按下面顺序试，每次之间**完整断电**（不行就拔电池 5 秒）再进：
1. `播放 + AF/AE LOCK + →`（我们的实测入口）
2. `播放 + AF/AE LOCK`（去掉 `→`；**不要**再按 MENU/SET+左点，那是 info 页，不出 USB）
3. `DISP + AF/AE LOCK`（G97 入口，记为回退）
4. 把"卡里有一张照片 + P 档"也当变量（G97 强调这一条；GX9 上我们没验证是否必需）

> 判据只有一个：设备管理器/`--list` 里出现 `04da:2370`。
> 出现别的 PID（`0x2372`=存储、`0x2382`=PTP）说明**进了普通模式**，不是 service 模式，重新进。

### 0.3 看不到 `04da:2370`
```bash
python port/gx9/usb_read.py --list          # 只枚举，不碰相机
```
- 一个 Panasonic 设备都没有 → 线/口/供电，或相机根本没开在 service 模式（回 §0.2 换组合）。
- 有 `04da:2370` 但工具打不开 → WinUSB 没绑：设备管理器应显示 Code 28（无驱动）→ Zadig →
  List All Devices → `04DA 2370`（名字可能显示 `DC-GX9`/`DC-G97`）→ WinUSB → Install Driver。

---

## 1. 先验工具（2 分钟）

```bash
python port/gx9/usb_read.py --selftest                    # 离线自检，必须 43/43（不碰相机）
python port/gx9/usb_read.py --list                        # 应看到 04da:2370
python port/gx9/ram_probe.py --read 0x0634fcd4 --wide     # 已真机验证的 0x48 单字读（u32）
```
期望：`0x0634fcd4 = 0x04f40194`（拍照）或 `0x05000194`（录像）/`0x05550194`（回放）；
去掉 `--wide` 只读低半字，应得 `0x0194`（后面 §2.2 就用这个值当新 opcode 的对照）。
- 若失败（无响应/坏帧）：说明 `0x48` 这台不可用或链路没通 → 退回 `0x5C` 块读（1 KiB/次），并**停止**后续新 opcode 实验。
- 若成功：后面的实验成本降低 1000 倍，且 §2 有了"同一个格子"的对照值。

---

## 2. 新 opcode 验证阶梯（5 分钟，本轮新增；**全部未真机验证**）

> 规则：**一条一条发**，记录**完整 16 字节回复**。任何一步超时 → 拔电池 5 s 重新进，**同一条最多一次**，
> 然后回退到 `0x5C`。**不要**为了"补一个半读"再 `read()` 一次（半读会让 dispatcher 挂死）。
> 整条阶梯 8–10 条命令，远低于会话上限。

### 2.1 `0x9B` 绝对半字读（先发这条，它最便宜且有跨机型已知值）
```bash
python port/gx9/usb_read.py --probe --send                # 零长度 0x5C：证明 dispatcher 在
python port/gx9/usb_read.py --word 0x80208000 --send      # 0x9B，期望 value 0xfe2b
```
**判据**：`value : 0xfe2b` → `0x9B` 在本机 1.5 可用；这个地址在 GX9（lfr）与 G97 上都是 `fe2b`，
是**机型无关**的"链路活着"判据。
- 回 `op 0x01` + 状态字节 → opcode 在、请求被拒：记下状态值，**不要**换地址硬试。
- 超时 → 停下，回退 `0x5C`。

### 2.2 `0x75` 与 `0x9B` 读同一个已知格子（本轮最值钱）
我们已用 `0x48` 在 **link `0x0634fcd4`** 读到 `0x04f40194`（低半字 `0x0194`）。
`0x48` 吃 link 地址，`0x5C/0x9B/0x75` 吃 **service 地址（link + 0x80000000）**，所以：
```bash
python port/gx9/ram_probe.py --read 0x0634fcd4                    # 对照（0x48，u16，应出 0x0194）
python port/gx9/usb_read.py --word 0x8634fcd4 --send              # 0x9B @ service alias
python port/gx9/usb_read.py --ram-word-at-link 0x0634fcd4 --send  # 0x75，index 0x031a7e6a
```
**判据**：两条新命令都出 `value : 0x0194` → 一次实验钉死三件事：
`0x9B` 可用、`0x75` 可用、**"service = link + 0x80000000" 对数据地址也成立**（此前只在代码地址上互证过）。
- `0x9B` 对、`0x75` 不对 → `0x75` 在 1.5 上不可用（记录；工具保留但标 unverified）。
- 两条都不超时但值不对 → 记录真实回复，**不要猜下标**（换算可能与 GX9 1.4 不同）。
- 可选复现 lfr 原坐标：`python port/gx9/usb_read.py --ram-word 0x104000 --send`，应得 `0xfe2b`。

### 2.3 `0x35` settings shadow 读（`0x38` 的可用替代）
```bash
python port/gx9/usb_read.py --settings 0x0000 --selector 0x10 --send
python port/gx9/usb_read.py --settings 0x0000 --selector 0x20 --send
```
**判据**：出现 `op 0x36` + 两字节数据 → `0x35` 可用。
注意：lfr 记录 selector `0x20` 的 **word 0 每次读都在变** —— **值变化不算失败**，只看帧是否合法。
边界（可选，别先做）：`--settings 0x0bff --selector 0x20` 应成功；`0x0c00` 预期被拒。

### 2.4 （可选、风险更高）`0x38` 对照实验
```bash
python port/gx9/usb_read.py --identify --send     # 16 条 0x38/area 0x20
```
**预期**：16 条全是 `0800ff0103…`（状态 `03`；lfr 的 emu 复现过这个回复）。
**若出现真数据**，说明我们的 `0x38` 操作数顺序错了、G97 diag 的顺序才对 —— 那时才改工具。

### 2.5 每步的出口
| 现象 | 处理 |
|---|---|
| 超时 | 拔电池 5 s → 重新进 service；同一条**最多一次**；改用 `0x5C` |
| `op 0x01` + 状态字节 | opcode 在但被拒：记状态值，**不当成可用** |
| 校验/数据都错 | 可能失步：**停**，不要二次 `read()` 去补 |
| 按键无响应（冻结） | 拔电池恢复；把触发命令写进本节 + `reports/proto-adopt.md` §4.3 |

---

## 3. memmode 收尾（5 分钟，确认一件事）

我们已知 `0x634fcd4` 是"两个独立 u16"：低半字恒 `0x0194`，高半字 `0x04f4/0x0500/0x0555`。
**要确认的是**：还有没有别的模式（P/A/S/M、iA、4K Photo、滤镜）会产生第 4、5 种值。

```bash
python port/gx9/ram_probe.py --watch --seconds 90 --interval 0.05 \
    --addr 0x0634fcd4 --addr 0x0634fcd6 --addr 0x0634fdc0 \
    --addr 0x063eaf000 2>/dev/null || true
```
（`0x063eaf000` 写错了会报错——正确是 `--addr 0x03eaf000`；照下面这行跑）

```bash
python port/gx9/ram_probe.py --watch --seconds 90 --interval 0.05 \
    --addr 0x0634fcd4 --addr 0x0634fcd6 --addr 0x0634fdc0 --addr 0x03eaf000 \
    --out out/ram_snap/mode_pasm.tsv
```
操作：**P → A → S → M → iA → 4K Photo → 回 P**，每档停 8 秒，屏幕确认模式确实切了。

**判据**：若 `0x634fcd6` 只出现 `0x04f4/0x0500/0x0555` 三种值 → 我们的三态判断覆盖全部模式，memmode 补丁可以定稿。

## 4. RAM 候选验证（15 分钟）

69 个候选（35 + 34）里，我们已知 20 个块有真机字节、14 个读回正好是菜单记录。
用单字读把**候选本身**的值取回来，和"它应该是表项/指针"的预期对照：

```bash
python port/gx9/ram_probe.py --file out/ram_candidates_list.txt --wide \
    --out out/ram_snap/cand_readback.tsv
```
（`out/ram_candidates_list.txt` 由下面的生成脚本产出）

生成脚本：
```bash
python - <<'EOF'
import csv
rows=[]
for f,col in (("out/ram_map.tsv","gx9_candidate"),("out/ram_candidates_v2.tsv","gx9_candidate")):
    for r in csv.DictReader(open(f,encoding="utf-8"),delimiter="\t"):
        v=(r.get(col) or "").strip()
        if v and v not in ("-","0x00000000"): rows.append(v)
open("out/ram_candidates_list.txt","w").write("\n".join(sorted(set(rows))))
print(len(set(rows)),"candidates")
EOF
```

**判据**：候选若是"菜单表项"，其值应落在 `0x5eb0000..0x5f00000` 或为小整数；若是"结构体基址"，应指向 RAM 且对齐。把不合理的标掉，合理的升 medium。

> 若 §2 的 `0x9B`/`0x75` 已验证可用，这一步可以改用它们（1 条命令 = 2 B），
> 但**先把本节用已验证的 `0x48` 跑通**，再用新 opcode 复读同样几个地址做交叉校验。

## 5. MENU_LIST 假设验证（10 分钟，最值钱）

NOVA 的 `MENU_LIST_ORIG = 0x1d22594`（GX80）有 8 处字面量引用；`code-final` 说这 8 处全在未映射函数里。
我们已解出 GX9 的菜单表在 **`0x5eb0800` / `0x5eb2000`**（8 字节记录 `id | flags | ptr`）。

**要验的假设**：`0x1d22594` 在 GX9 的对应物就在 `0x5eb0xxx` 一带。

```bash
python port/gx9/ram_watch.py --snapshot out/ram_snap/menu_a \
    --add 0x5eb0000 --add 0x5eb0400 --add 0x5eb1400 --add 0x5eb1c00 \
    --add 0x5eb2000 --add 0x5eb2400
```
然后**进菜单一次、退出**，再拍一张 `menu_b`，跑 `--diff menu_a menu_b`。
中间变化的那几个 8 字节记录，就是"菜单被打开"的直接证据；它们的地址与 `0x1d22594` 的结构角色一致时，就能把 MENU_LIST 那条链定下来。

## 6. 设置区字段（10 分钟，可选）

已定 22/43。剩下的 21 个需要"单设置差分"：
1. 进菜单把**画质**从 FINE 改成 RAW（停 5 秒）；
2. 再改成 RAW+FINE（停 5 秒）；
3. 回 FINE。

同时盯 `0x3eaf000` 块：
```bash
python port/gx9/ram_watch.py --snapshot out/ram_snap/set_a --add 0x3eaf000 --add 0x3eaf400
# 改设置后
python port/gx9/ram_watch.py --snapshot out/ram_snap/set_b --add 0x3eaf000 --add 0x3eaf400
```
变化字节 → 对照 GX9 设置块布局（`reports/settings-bridge.md`），把剩余的字段槽钉死。

## 6.9 写入窗口（flow-trace 结论，2026-12-06）

- 验签门 `0x04027808` 在 updater 内部，**发生在用户点 Yes 之后**；且**验签与写 flash 在同一函数、同一次调用里，中间不重启**
  （全镜像 `0xE000ED0C`/`0x05FA0004`/`0x40084000` 命中 **0**；重启只在进度 100% 之后）。
- **推荐窗口：相机弹出"是否更新"询问、还没点 Yes 时写入；再早一点（卡被识别后）也安全。**
  **不要等按了 Yes 再写**——`0x04027808` 距首次进度回调只有约 0x200 B，人工来不及。
- 公钥消费点已追到：`[0x04622BEC+0x58]=0x04622BAA` → `0x0402783A ldr r1,[r0,#0x58]` → `memcpy` 0x40 → `0x0402AF82` → `0x0402B82A`（P-256 核心）。**所以 Route A 写 RAM 公钥确实会生效。**
- `0x03F18000` 所在的 4 KB 页有固件自身的 `strb` 写（`0x04266B38`→`0x03F18CBB`）→ **页可写**；但 policy 那 1 KiB 块本身无写，MPU 是否按 1 KiB 子区设只读仍未知。

## 7. 安装阶段（写路由；本文件唯一会写相机的章节）

> 工具：`port/gx9/write_route_gx9.py`。默认 `--plan`：只打印帧、做全部离线守卫，**0 帧**。
> `--apply` / `--restore` 必须带 `--yes-i-understand`；`--route=pubkey --apply` 还要 `--key`。
> 写的是**运行中的 RAM**，工具**不写 flash**；断电 = 回到官方值。三条路线的对比与决策理由见
> `reports/write-route.md`。

### 6.9 写入窗口（flow-trace 结论，2026-12-06）

- 验签门 `0x04027808` 在 updater 内部，**发生在用户点 Yes 之后**；且**验签与写 flash 在同一函数、同一次调用里，中间不重启**
  （全镜像 `0xE000ED0C`/`0x05FA0004`/`0x40084000` 命中 **0**；重启只在进度 100% 之后）。
- **推荐窗口：相机弹出"是否更新"询问、还没点 Yes 时写入；再早一点（卡被识别后）也安全。**
  **不要等按了 Yes 再写**——`0x04027808` 距首次进度回调只有约 0x200 B，人工来不及。
- 公钥消费点已追到：`[0x04622BEC+0x58]=0x04622BAA` → `0x0402783A ldr r1,[r0,#0x58]` → `memcpy` 0x40 → `0x0402AF82` → `0x0402B82A`（P-256 核心）。**所以 Route A 写 RAM 公钥确实会生效。**
- `0x03F18000` 所在的 4 KB 页有固件自身的 `strb` 写（`0x04266B38`→`0x03F18CBB`）→ **页可写**；但 policy 那 1 KiB 块本身无写，MPU 是否按 1 KiB 子区设只读仍未知。

## 7.0 顺序（前一级不过，不许做下一级）

```
Stage 0 离线自检（0 帧）
   -> Stage 1 reversible padding 写/还原（7 帧，验证 0x9c 在**这台**机身上能写）
      -> Stage 2 Route B：policy 半字 01 00（7 帧，2 字节）
         -> 失败则断电（不重试、不换地址）
            -> Stage 3 Route A：公钥 64 B（100 帧，32 次写）
```

**为什么 Stage 2 之前必须先做 Stage 1**：`0x9c` 的 handler（`0x053FB4AE`）零地址检查，写错地址 =
dispatcher 挂死、没有异常恢复。Stage 1 打的是 postboot3 尾部 `FF` 填充（lfr 在真 GX9 1.4 上往返验证过，
我们 V1.5 的 `07_postboot3.bin` 与它逐字节相同），用它先证明"传输/组帧/字节序/回读"四件事，风险最低。
Stage 1 不过 = 写通道在这台机身上不成立，Stage 2/3 都不做。

### 6.9 写入窗口（flow-trace 结论，2026-12-06）

- 验签门 `0x04027808` 在 updater 内部，**发生在用户点 Yes 之后**；且**验签与写 flash 在同一函数、同一次调用里，中间不重启**
  （全镜像 `0xE000ED0C`/`0x05FA0004`/`0x40084000` 命中 **0**；重启只在进度 100% 之后）。
- **推荐窗口：相机弹出"是否更新"询问、还没点 Yes 时写入；再早一点（卡被识别后）也安全。**
  **不要等按了 Yes 再写**——`0x04027808` 距首次进度回调只有约 0x200 B，人工来不及。
- 公钥消费点已追到：`[0x04622BEC+0x58]=0x04622BAA` → `0x0402783A ldr r1,[r0,#0x58]` → `memcpy` 0x40 → `0x0402AF82` → `0x0402B82A`（P-256 核心）。**所以 Route A 写 RAM 公钥确实会生效。**
- `0x03F18000` 所在的 4 KB 页有固件自身的 `strb` 写（`0x04266B38`→`0x03F18CBB`）→ **页可写**；但 policy 那 1 KiB 块本身无写，MPU 是否按 1 KiB 子区设只读仍未知。

## 7.1 Stage 0：离线自检（0 帧，不插相机也能跑）

```bash
python port/gx9/test_write_route.py
python port/gx9/write_route_gx9.py --route=policy
python port/gx9/write_route_gx9.py --route=padding
python port/gx9/write_route_gx9.py --route=pubkey --key <项目公钥 JSON/hex>
```

判据（全部必须成立）：

- `test_write_route.py`：`26/26 tests passed`；负向路径 21 条（要求 ≥8），含
  **"坏地址在任何帧发出前被拦"**、ACK 但值不对、回读不符、pubkey 指纹不符。
- 三个 plan 的 `source … sha256` 与 `expected … sha256` 必须正好是：

| 路线 | 官方块（source） | 写后块（expected） |
|---|---|---|
| policy | `c71ef6f5…bb502` | `8a5680e0…362321` |
| padding | `1d9f0f5e…541f26f` | `4ef2bbcb…8159b59` |
| pubkey | `3a2845f6…98ff6cc` | `2814c6c3…f451807` |

- 离线块哈希不符 → 工具直接 REFUSED（说明盘上的 `03_program.bin` / `07_postboot3.bin` 不是这套地址的来源）。
- 回滚：无（0 帧）。

### 6.9 写入窗口（flow-trace 结论，2026-12-06）

- 验签门 `0x04027808` 在 updater 内部，**发生在用户点 Yes 之后**；且**验签与写 flash 在同一函数、同一次调用里，中间不重启**
  （全镜像 `0xE000ED0C`/`0x05FA0004`/`0x40084000` 命中 **0**；重启只在进度 100% 之后）。
- **推荐窗口：相机弹出"是否更新"询问、还没点 Yes 时写入；再早一点（卡被识别后）也安全。**
  **不要等按了 Yes 再写**——`0x04027808` 距首次进度回调只有约 0x200 B，人工来不及。
- 公钥消费点已追到：`[0x04622BEC+0x58]=0x04622BAA` → `0x0402783A ldr r1,[r0,#0x58]` → `memcpy` 0x40 → `0x0402AF82` → `0x0402B82A`（P-256 核心）。**所以 Route A 写 RAM 公钥确实会生效。**
- `0x03F18000` 所在的 4 KB 页有固件自身的 `strb` 写（`0x04266B38`→`0x03F18CBB`）→ **页可写**；但 policy 那 1 KiB 块本身无写，MPU 是否按 1 KiB 子区设只读仍未知。

## 7.2 Stage 1：reversible padding（7 帧）

目标 `0x85370020`（postboot3 尾部 `FF` 填充；块 `0x85370000` 官方 `1d9f0f5e…`，`+0x20` = `ff ff`）。
先 apply（写 `a5 5a`）再立刻 restore（写回 `ff ff`）：

```bash
python port/gx9/write_route_gx9.py --route=padding --apply --yes-i-understand \
    --dump-block out/gx9_pad_before.bin --report out/gx9_pad_apply.json
python port/gx9/write_route_gx9.py --route=padding --restore --yes-i-understand \
    --report out/gx9_pad_restore.json
```

判据：

- apply 打印 `OK 1/1 write(s) proven by readback`；`report` 里 `slot_after = a55a`、
  `byte_order` 为 `memory` 或 `swapped`（`0x9b` 的字节序在这里第一次被钉死，见 `reports/installer-write-port.md` V4）。
- restore 打印 `1/1`，`block_after_sha256` 回到 `1d9f0f5e…`。
- 工具写的 `0x9c` 帧是 `0800ff9c20003785a55a000000007600`，与 lfr 在真 GX9 1.4 上抓到的帧**逐字节相同**
  （离线测试 `test_plan_padding_is_byte_identical_to_the_lfr_capture` 钉了这一条）。
- 块读不通、或 `+0x20` 不是 `ff ff` → 停（槽外字节漂移需 `--allow-block-drift --dump-block` 并人工确认）。
- 回滚：`--restore --route=padding --yes-i-understand`；或直接断电。
- 失败（超时/无回复）：**立刻断电** 5 s，重进 service；同一条最多发一次。Stage 1 不过 → 停在这里。

### 6.9 写入窗口（flow-trace 结论，2026-12-06）

- 验签门 `0x04027808` 在 updater 内部，**发生在用户点 Yes 之后**；且**验签与写 flash 在同一函数、同一次调用里，中间不重启**
  （全镜像 `0xE000ED0C`/`0x05FA0004`/`0x40084000` 命中 **0**；重启只在进度 100% 之后）。
- **推荐窗口：相机弹出"是否更新"询问、还没点 Yes 时写入；再早一点（卡被识别后）也安全。**
  **不要等按了 Yes 再写**——`0x04027808` 距首次进度回调只有约 0x200 B，人工来不及。
- 公钥消费点已追到：`[0x04622BEC+0x58]=0x04622BAA` → `0x0402783A ldr r1,[r0,#0x58]` → `memcpy` 0x40 → `0x0402AF82` → `0x0402B82A`（P-256 核心）。**所以 Route A 写 RAM 公钥确实会生效。**
- `0x03F18000` 所在的 4 KB 页有固件自身的 `strb` 写（`0x04266B38`→`0x03F18CBB`）→ **页可写**；但 policy 那 1 KiB 块本身无写，MPU 是否按 1 KiB 子区设只读仍未知。

## 7.3 Stage 2：Route B —— policy 半字（7 帧，2 B）

目标 `0x83F1801A ← 01 00`（块 `0x83F18000`，官方 `c71ef6f5…`，槽内 `00 00`）。
它让 `0x0402780E` 跳过 TOC ECDSA 与逐节明文 SHA-256，**包不再需要签名**（含义见 `reports/write-route.md` §5）。

前置：Stage 1 全绿；相机已弹出更新询问、**用户还没点 Yes**（写窗口，见
`reports/installer-write-port.md` §1.4 P6）。

```bash
python port/gx9/write_route_gx9.py --route=policy          # 先看 7 帧
python port/gx9/write_route_gx9.py --route=policy --apply --yes-i-understand \
    --dump-block out/gx9_policy_before.bin --report out/gx9_policy_apply.json
```

判据：

- `OK 1/1 write(s) proven by readback`；`slot_after = 0100`；`block_after_sha256 = 8a5680e0…`；`byte_order` 已记录。
- ACK 只是"请求被收下"，**不算成功**；成功只看回读。
- 只认这 7 帧的顺序：`0x5c ×2 → 0x9b(写前) → 0x9c ← 0100 → 0x5c ×2 → 0x9b(回读)`。
- 失败即停：工具打印 `已写 N/M` + 已写地址 + 回滚命令；**不要重发同一条**。
- 回滚：`python port/gx9/write_route_gx9.py --restore --route=policy --yes-i-understand`
  （写回 `00 00`，块哈希应回到 `c71ef6f5…`）；或断电。
- 若块内**槽外**有 owner 专属字节（lfr 记录 1.4 有 7 处与官方默认不同）：默认 STOP；dump 后人工确认，
  才用 `--allow-block-drift --dump-block <path>`。

#### 6.9 写入窗口（flow-trace 结论，2026-12-06）

- 验签门 `0x04027808` 在 updater 内部，**发生在用户点 Yes 之后**；且**验签与写 flash 在同一函数、同一次调用里，中间不重启**
  （全镜像 `0xE000ED0C`/`0x05FA0004`/`0x40084000` 命中 **0**；重启只在进度 100% 之后）。
- **推荐窗口：相机弹出"是否更新"询问、还没点 Yes 时写入；再早一点（卡被识别后）也安全。**
  **不要等按了 Yes 再写**——`0x04027808` 距首次进度回调只有约 0x200 B，人工来不及。
- 公钥消费点已追到：`[0x04622BEC+0x58]=0x04622BAA` → `0x0402783A ldr r1,[r0,#0x58]` → `memcpy` 0x40 → `0x0402AF82` → `0x0402B82A`（P-256 核心）。**所以 Route A 写 RAM 公钥确实会生效。**
- `0x03F18000` 所在的 4 KB 页有固件自身的 `strb` 写（`0x04266B38`→`0x03F18CBB`）→ **页可写**；但 policy 那 1 KiB 块本身无写，MPU 是否按 1 KiB 子区设只读仍未知。

## 7.3.1 Stage 2 之后的安装窗口

写成功后**不要断电**，立刻在相机上完成那次安装（用户按 Yes）。这就是上游的"两步走"：
RAM 写解决"谁的签名被接受"，相机自己的更新器解决"内容进 flash"。装完重启后，policy 半字回到 flash 里的
`00 00`（除非落盘改 `eep_fix+0x1801A`，本工具**不**做落盘）。

- 装成功 → 保存 `out/gx9_policy_apply.json`，进入刷后复核（`reports/installer-write-port.md` §2.8 步 8）。
- 装失败/相机拒绝 → 记错误码；先 `--restore` 或断电，再分析；**不要**在 policy=1 的状态下反复试。

### 6.9 写入窗口（flow-trace 结论，2026-12-06）

- 验签门 `0x04027808` 在 updater 内部，**发生在用户点 Yes 之后**；且**验签与写 flash 在同一函数、同一次调用里，中间不重启**
  （全镜像 `0xE000ED0C`/`0x05FA0004`/`0x40084000` 命中 **0**；重启只在进度 100% 之后）。
- **推荐窗口：相机弹出"是否更新"询问、还没点 Yes 时写入；再早一点（卡被识别后）也安全。**
  **不要等按了 Yes 再写**——`0x04027808` 距首次进度回调只有约 0x200 B，人工来不及。
- 公钥消费点已追到：`[0x04622BEC+0x58]=0x04622BAA` → `0x0402783A ldr r1,[r0,#0x58]` → `memcpy` 0x40 → `0x0402AF82` → `0x0402B82A`（P-256 核心）。**所以 Route A 写 RAM 公钥确实会生效。**
- `0x03F18000` 所在的 4 KB 页有固件自身的 `strb` 写（`0x04266B38`→`0x03F18CBB`）→ **页可写**；但 policy 那 1 KiB 块本身无写，MPU 是否按 1 KiB 子区设只读仍未知。

## 7.4 失败则断电（Stage 2 与 Stage 3 之间）

- 任何 `0x9c` 超时/无回复：立即拔电池 5 s，重进 service。**不重试、不换地址硬试。**
- 断电后所有改动消失（RAM only）——这既是"失败恢复"，也是"临时生效"的原理。
- 如果 Stage 2 的回读不符（`01 00` 没写进去）：说明 `0x83F1801A` 所在页在这台机身上不可写（或写到了 cache 别名）。
  这时**不要**继续 Stage 2，直接按 §7.5 评估 Stage 3（公钥路线），并把这台机的结论记进
  `reports/write-route.md` §7（对应未决 U1/V3）。

### 6.9 写入窗口（flow-trace 结论，2026-12-06）

- 验签门 `0x04027808` 在 updater 内部，**发生在用户点 Yes 之后**；且**验签与写 flash 在同一函数、同一次调用里，中间不重启**
  （全镜像 `0xE000ED0C`/`0x05FA0004`/`0x40084000` 命中 **0**；重启只在进度 100% 之后）。
- **推荐窗口：相机弹出"是否更新"询问、还没点 Yes 时写入；再早一点（卡被识别后）也安全。**
  **不要等按了 Yes 再写**——`0x04027808` 距首次进度回调只有约 0x200 B，人工来不及。
- 公钥消费点已追到：`[0x04622BEC+0x58]=0x04622BAA` → `0x0402783A ldr r1,[r0,#0x58]` → `memcpy` 0x40 → `0x0402AF82` → `0x0402B82A`（P-256 核心）。**所以 Route A 写 RAM 公钥确实会生效。**
- `0x03F18000` 所在的 4 KB 页有固件自身的 `strb` 写（`0x04266B38`→`0x03F18CBB`）→ **页可写**；但 policy 那 1 KiB 块本身无写，MPU 是否按 1 KiB 子区设只读仍未知。

## 7.5 Stage 3：Route A —— 公钥 64 B（100 帧）

目标 `0x84622BAA..0x84622BE9 ← 我们的 P-256 公钥`（块 `0x84622800`，官方 `3a2845f6…`，写后 `2814c6c3…`）。

前置：Stage 2 失败（或必须保留验签语义）；key 文件的 sha256 已人工核对（默认必须是项目公钥
`76d1a6ba…f821`，否则要显式 `--expect-fingerprint <sha256>` 或 `--allow-any-key`）；块哈希 == `3a2845f6…`。

```bash
python port/gx9/write_route_gx9.py --route=pubkey --key out/project_pub.json
python port/gx9/write_route_gx9.py --route=pubkey --apply --yes-i-understand \
    --key out/project_pub.json --dump-block out/gx9_key_before.bin \
    --report out/gx9_key_apply.json
```

判据：

- `OK 32/32 write(s) proven by readback`；`slot_after` == 公钥 64 B；`block_after_sha256 = 2814c6c3…`。
- 100 帧 = 4 × `0x5c` + 64 × `0x9b` + 32 × `0x9c`；写前读完**全部 32 个**地址才开写，这是硬守卫，不建议省。
- 回滚：`python port/gx9/write_route_gx9.py --restore --route=pubkey --yes-i-understand`
  （官方 64 B 从 `out/gx9_dec/03_program.bin` 的 `+0x7A2BAA` 取，写后块哈希应回到 `3a2845f6…`）；或断电。
- 失败：打印 `已写 N/M` 与已写地址；先 restore（可选 `--auto-rollback`），不行就断电。
- 装包：包必须用**对应私钥**重签（TOC 摘要 + `0x220` 签名 + `0x40` CRC，顺序不能反）。
  第一次装完、公钥进 flash 后（V8），第二次不需要再写 RAM。

### 6.9 写入窗口（flow-trace 结论，2026-12-06）

- 验签门 `0x04027808` 在 updater 内部，**发生在用户点 Yes 之后**；且**验签与写 flash 在同一函数、同一次调用里，中间不重启**
  （全镜像 `0xE000ED0C`/`0x05FA0004`/`0x40084000` 命中 **0**；重启只在进度 100% 之后）。
- **推荐窗口：相机弹出"是否更新"询问、还没点 Yes 时写入；再早一点（卡被识别后）也安全。**
  **不要等按了 Yes 再写**——`0x04027808` 距首次进度回调只有约 0x200 B，人工来不及。
- 公钥消费点已追到：`[0x04622BEC+0x58]=0x04622BAA` → `0x0402783A ldr r1,[r0,#0x58]` → `memcpy` 0x40 → `0x0402AF82` → `0x0402B82A`（P-256 核心）。**所以 Route A 写 RAM 公钥确实会生效。**
- `0x03F18000` 所在的 4 KB 页有固件自身的 `strb` 写（`0x04266B38`→`0x03F18CBB`）→ **页可写**；但 policy 那 1 KiB 块本身无写，MPU 是否按 1 KiB 子区设只读仍未知。

## 7.6 每次运行都要留下的证据

| 文件 | 来源 | 用途 |
|---|---|---|
| `out/gx9_*_before.bin` | `--dump-block` | 现场 1 KiB 块，事后可复算 |
| `out/gx9_*_apply.json` | `--report` | 帧清单、前后块哈希、`byte_order`、`已写 N/M` |
| `out/gx9_*_restore.json` | `--report` | 回滚证据（块哈希回到官方值） |
| plan 文本 | 终端 | 实际要发的帧（地址/值/校验和/预期回复） |

### 6.9 写入窗口（flow-trace 结论，2026-12-06）

- 验签门 `0x04027808` 在 updater 内部，**发生在用户点 Yes 之后**；且**验签与写 flash 在同一函数、同一次调用里，中间不重启**
  （全镜像 `0xE000ED0C`/`0x05FA0004`/`0x40084000` 命中 **0**；重启只在进度 100% 之后）。
- **推荐窗口：相机弹出"是否更新"询问、还没点 Yes 时写入；再早一点（卡被识别后）也安全。**
  **不要等按了 Yes 再写**——`0x04027808` 距首次进度回调只有约 0x200 B，人工来不及。
- 公钥消费点已追到：`[0x04622BEC+0x58]=0x04622BAA` → `0x0402783A ldr r1,[r0,#0x58]` → `memcpy` 0x40 → `0x0402AF82` → `0x0402B82A`（P-256 核心）。**所以 Route A 写 RAM 公钥确实会生效。**
- `0x03F18000` 所在的 4 KB 页有固件自身的 `strb` 写（`0x04266B38`→`0x03F18CBB`）→ **页可写**；但 policy 那 1 KiB 块本身无写，MPU 是否按 1 KiB 子区设只读仍未知。

## 7.7 一句话红线

- 只走 `0x9c`；`0x70`、地址 `0x40000000`、`0x48` 写模式一律拒（工具在发出前拦）。
- 写前必须读过同一地址（`0x5c` + 每个写地址 `0x9b`）；写后必须回读（ACK 不算证据）。
- 每条写只发一次；失败就停、就打印回滚命令、就断电。
- 本工具**不写 flash**；GX9 没有公开的变砖恢复方案，所以 Stage 3 之后才轮到 SD 包
  （`reports/installer-write-port.md` §3.5，**不可逆**）。

## 8. 结束时

```bash
python port/gx9/verify.py            # 8 项指标
python tests/todo_gate.py            # 台账
```
把 `out/ram_snap/*` 全部保存（它们是后续离线分析的证据）。

---

## 附：本轮**不需要**相机的东西（已全部离线完成）

- SDK 43/43、NOVA 树 0 error、链接 `_end 0xB07DAC < 0xB33000`；
- 源补丁两件（memmode 语义、rom_desc 重生成）+ 7 条角色裁决；
- 642 个新函数级锚点（留出验证 270/270 正确）；
- 4K/per-LVM/调色板的表结构与 19 条地址；
- 服务命令表（`0x34/0x35/0x38/0x3a/0x48/0x49/0x5c/0x75/0x9b`，以及两条红线）；
  本轮把 `0x9B`/`0x75`/`0x35` 三个只读 op 做进 `usb_read.py`（离线自检 43/43，**未真机验证**），
  并补上一条只读闸门漏洞（`0x48` 的写选择子）。依据：`reports/proto-adopt.md`。
