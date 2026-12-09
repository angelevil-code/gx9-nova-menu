# gx9-nova-menu

> **[中文](#中文) · [English](#english)**

**在 Panasonic Lumix DC-GX9 上跑 NOVA 菜单 —— 卡上载荷、只碰 RAM、断电即恢复。**
*Run the NOVA menu on a Panasonic Lumix DC-GX9 as a RAM-only SD-card payload — power off and everything is gone.*

> 与 Panasonic 无关联。**只在你自己拥有的机器上、自担风险使用。**
> Not affiliated with Panasonic. **Use only on hardware you own, at your own risk.**
> 开始前先读救回手册 / Read [`reports/recovery.md`](reports/recovery.md) first.

---

# 中文

把 NOVA 的界面接管到相机自己的屏幕上（864×480 面板，1:1 无缩放），支持中文、上下选行、
改值并持久化、6 页菜单、强调色、按键静音和关掉相机的 OSD 叠层。运行时**不写 flash**、
不改固件、不碰 EEPROM：所有代码都从 SD 卡读进 RAM，关机或拔电池即完全恢复。

## 现在能做什么

当前载荷是 **`navv5`**（= navv4 + 按键静音）。下表按 **2026-12-09** 的真机情况分两档，
**没上过真机的一律放在"尚未真机验证"里**，离线断言全绿不等于真机通过。

**真机已验证**

| 能力 | 状态 |
|---|---|
| 一次性刷机 + 卡载荷加载（插卡约 5 秒进载荷） | ✅ |
| 全屏接管相机屏幕（864×480，右侧 144 px 填背景） | ✅ |
| 中文界面（自造语言包，逐字号打包字形） | ✅ 逐像素 0 差异 |
| 8 个键位实测（↑ ↓ ← → / MENU-SET / Fn2 / AF-AE / PLAYBACK） | ✅ 掩码逐键核对 |
| ↑/↓ 选行 / SET 改值 / Fn2 退出回固件 | ✅ |
| 4 页翻页（←/→） | ✅ |
| 强调色真变色 | ✅ 目视 + 日志 |
| 改值写盘：插卡后卡上出现 `NOVAUI.CFG` | ✅ 文件真机出现（重插读回未单独复测） |

**尚未真机验证**

| 能力 | 现状 |
|---|---|
| 6 页菜单（28 行 / 121 值） | navv4 起就有，离线 745 条断言全过；真机只跑过 4 页 |
| `OSDOFF=1` 关相机 OSD 叠层 | 离线 7/7 + navv4 的 38 条全过，真机未试 |
| `MUTEKEY=1` 按键静音 | navv5 的 136 条（T1–T6）全过，真机未试 |
| navv4 的两个缺陷修复 | 改值态按 ←/→ 会误翻页、首次落盘把默认值写成 0；都已改，真机未复测 |

## 载荷演进

| 载荷 | 相对上一版新增 | 产物 |
|---|---|---|
| `novahold` | 英文基线：冻结上屏 + NOVA 界面（随后有中文版 `NOVAHOLD_ZH`） | `artifacts/GX9LDR_NOVAHOLD_ZH.BIN`（196,404 B） |
| `navv2` | 改值 + 持久化（`NOVAUI.CFG`） | 201,172 B |
| `navv3` | 4 页 + 强调色 | 204,448 B |
| `navv4` | 6 页 / 28 行 / 121 值；`OSDOFF`；修掉改值态误翻页与首次落盘默认值 | 207,472 B |
| `navv5` | `MUTEKEY`（= navv4 + 按键静音） | **208,460 B**，sha256 `5c6cc1881c1cd151fce1a929bb4254b4bfa68f34b50c01a8dfaf1ad01747c26c` |

## 它是怎么工作的

```
SD 卡                     闪存（一次性刷）                       RAM
┌──────────────┐   ┌─────────────────────────────┐   ┌────────────────────┐
│ GX9LDR.BIN   │   │ 0x0407D030 原: bl 0x0407C8EE │   │ 0x00A13000 载荷     │
│ (NOVA + 菜单)│   │            改: bl 0x03E9F000 │   │                    │
└──────────────┘   │ 0x03E9F000  152 B stub:     │   │                    │
                   │  fs_open→fs_read→校验魔数   │   │                    │
                   │  →清缓存→blx 载荷           │   │                    │
                   └─────────────────────────────┘   └────────────────────┘
                                  ↑ 卡插入时由固件自己的 loader 回调触发
```

1. **一次性**：刷一个自建固件包，只把 `0x0407D030` 的一条 `bl` 改成指向我们 152 B 的 stub。
   整包相对官方只差 **189 B / 4 处**（[`reports/firmware-delta-1.54.md`](reports/firmware-delta-1.54.md)）。
2. **每次插卡**：固件的卡片挂载回调进入 stub → 从卡读 `GX9LDR.BIN` → 校验 `GXLD` 魔数 →
   清缓存 → 跳进载荷。任何一步失败**尾调用原函数**，相机行为与官方完全一致。
3. **显示接管**：载荷钩住 EGL 交换漏斗 `0x0480A442`，冻结上屏、按自己的内容合成，
   并写回调用者的 `*out`（索引语义保持）。退出时写回原 4 字节 + 清 I-cache。
4. **按键静音**（`MUTEKEY=1`）：把相机按键记录发布者入口 `0x041B4EE4` 的 4 字节改成
   `01 20 70 47`（`movs r0,#1; bx lr`），相机不再在每次按键时停帧。写之前逐条硬校验站点与
   调用者形状，任一条不成立**一个字节都不写**；4 条退出路径都先恢复原 4 字节再清 cache。
5. **关叠层**（`OSDOFF=1`）：28 B stub 清 LCD 可见性字的 `v[8]`（`+0x1CC` bit0）。
   `v[7]` 是我们自己的帧，**碰它必黑屏**。

> **基线固件**：官方 **Ver.1.5**（2020-07-21），下载包 `GX9__V15.zip` 100,196,752 B，
> 解出的 `GX9__V15.bin` 102,538,240 B，sha256 `c08354c9…b801`；
> 头部版本字 `0x0151`（BCD，读作 1.5.1，**不是**官方版本号"1.51"）。
> 本项目所有改动的基线就是这个镜像。

## 仓库结构

```
port/gx9/            载荷与工具（C + ARM 汇编 + Python 测试）
  novahold/          英文菜单载荷（基线）
  navv2/             v2：改值 + 持久化
  navv3/             v3：多页 + 强调色
  navv4/             v4：6 页 + OSDOFF + 两个缺陷修复
  navv5/             v5：navv4 + MUTEKEY（按键静音）
  hookdraw/          诊断载荷（冻结 / 损坏定位 / 按键捕获）
  navlib/            菜单库（值存储、页面定义）
  nova_ui/           NOVA 界面移植 + 中文语言包
  cjk/               语言包打包器（mklang.py）
kit/                 固件容器工具（解密 / 重建 / 调用者扫描）
tests/               跨模块测试（卡包端到端、文档数字一致性）
reports/             技术报告（固件差量、救回手册、显示链路、协作记录）
docs/                文档索引（从 reports/ 里挑重点）
artifacts/           已发布的载荷 + 语言包 + 示例 CFG
verify_all.sh        一条命令跑全部门禁
```

## 构建与验证

依赖：clang（ARM 目标）、Python 3、`unicorn` / `capstone`（纯离线断言）。

```sh
sh verify_all.sh                                    # 22 道门禁
sh port/gx9/navv5/build_navv5.sh                    # 只构建 v5（内部 1,390 条断言）
sh port/gx9/navv4/build_navv4.sh                    # 只构建 v4
python port/gx9/hookdraw/test_hookdraw_keycap.py    # 按键捕获 12 条断言
```

当前：**22 道门禁**（含 `build_navv4.sh`、`build_navv5.sh`；其中 2 道按设计以退出码 1 记 KNOWN）。
`build_navv5.sh` 会重新构建并逐字节比对 navv5 与 navv4，再跑两边的全套断言（**1,390 条**）；
产物 `out/GX9LDR_NAVV5.BIN` = **208,460 B**，sha256 `5c6cc188…`。

## 放到相机上

1. 构建 navv5：`sh port/gx9/navv5/build_navv5.sh`，得到 `out/GX9LDR_NAVV5.BIN`。
   把它改名为 `GX9LDR.BIN`，连同 `NOVAHOLD.CFG`（里面写 `MUTEKEY=1`）和 `NOVALANG.BIN`
   放到卡根。`artifacts/` 里是此前已发布的载荷和示例 CFG，可直接对照。
2. 相机开机 → 插卡 → 约 5 秒后屏幕换成 NOVA 菜单。
3. **↑/↓** 选行，**MENU/SET** 进编辑、再按一次确认，**Fn2** / **AF-AE LOCK** 退出，**←/→** 翻页。
4. 取卡 / 关机即恢复；`HOLD` 超时也会自己释放并回到取景。

> CFG 必须 ≤ 512 字节（固件会静默截断），文件名用 8.3。
> `OSDOFF` / `MUTEKEY` 默认都是 0；要试就一次只开一个，出问题先把该行改回 0 或直接断电。

## 安全设计

- **只写 RAM**：载荷没有任何 flash 写入路径；`0x70` 写命令与 `0x40000000` 地址是红线。
- **失败必返回**：loader stub 三条失败分支全部落到同一出口，尾调用原函数。
- **改动可对账**：闪存只改 189 B，有逐字节 diff 报告可核对。
- **静音只动 4 字节**：`MUTEKEY=1` 只写按键发布者入口那 4 个字节，站点不是预期字节
  （换固件版本）就一个字节都不写；退出时只恢复自己的那 4 字节，别人改过的绝不覆盖。
- **校验不过就放行**：显示钩子在几何/字节校验失败时立即放行，不当场"猜"。
- **可卸载**：刷回官方固件包即清除全部改动（`reports/recovery.md` §4）。

## 我们与另一条技术路线的关系

同一台机器上还有一条独立路线 [`FuchaZ/gx9-firmware-lab`](https://github.com/FuchaZ/gx9-firmware-lab)
（热插卡 + 自建签名链），我们走卡载荷；两边的地址和字节结论交叉核对过，没有冲突。

- **借用**（都自己复核过）：① 把按键发布者入口 `0x041B4EE4` 改成 `movs r0,#1; bx lr`，相机就
  收不到键 —— 这就是 navv5 的 `MUTEKEY`（`verify_sites.py` 22/22 PASS）；② AVIO 输出路径与结构确实存在。
- **规避**：替换入口前 4 字节是 guard 分支的函数（`cmp r0,#9` / `bhs` 被跳过 → `tbb` 越界）会跳飞；
  LUT 图像段的槽没激活（`table[0]==0`）时写多少节点都无效。细节见
  [`reports/adopt-or-avoid-2026-12-09.md`](reports/adopt-or-avoid-2026-12-09.md)。

## ⚠️ 已知限制（务必先读）

这份移植目前的定位是"**界面接管 + 少量真的能改的设置**"，不是完整的相机菜单替代品：

| 项 | 真实行为 |
|---|---|
| **强调色** | ✅ 真的改变画面高亮颜色 |
| **翻页 / 选行 / 退出 / 持久化** | ✅ 真的工作 |
| **页 1–5 的相机设置行（画质/曝光/对焦等）** | ⚠️ **只改屏幕显示，不改相机**；那些行显示的"当前值"是**占位值**，不是相机的真实设置 |
| **语言行** | ⚠️ **只记录，不切换界面**（卡上语言包只带中文） |
| 改值态提示 | ⚠️ 进入/退出改值态**画面无变化**；改值态按 Fn2 = 撤销，不是退出 |

> 为什么保留这些行：它们是 NOVA 菜单模型的移植目标，页面/值列表按上游 `pages.c` 原样搬过来，
> 但"把值真正写进相机"需要逐个设置项找到固件写入点，目前只完成了强调色这一条。

## 兼容与许可

- 目标机型：**DC-GX9（国行实测）**；同代 GX 系可能适用但**未验证**。
- 界面层来自 [NOVA](https://github.com/frxncyyy/nova)（Commons Clause），移植代码与产物
  **沿用同一许可**，见 [`LICENSE-NOVA.md`](LICENSE-NOVA.md)。**禁止商业售卖**。
- 仓库**不包含**官方固件镜像、固件解密密钥或 EEPROM/内存转储。

---

# English

This project takes over the camera's own display (864×480 panel, 1:1, no scaling) with the
[NOVA](https://github.com/frxncyyy/nova) UI: Chinese localization, row navigation, value editing
that persists, a six-page menu, accent colours, key mute, and switching the camera's OSD overlay off.

It **never writes flash at runtime**, never patches the firmware in memory, and never touches
EEPROM: everything is loaded from the SD card into RAM. Power the camera off and nothing remains.

## What works

The current payload is **`navv5`** (= navv4 + key mute). The two tables below split the state as of
**2026-12-09**; anything that has not been on the camera stays in the second table —
green offline gates are not a hardware pass.

**Verified on hardware**

| Capability | Status |
|---|---|
| One-time flash + card payload load (≈5 s after insertion) | ✅ |
| Full-screen takeover (864×480, right 144 px filled) | ✅ |
| Chinese UI (custom language pack, per-font glyph packing) | ✅ 0-pixel diff |
| 8 keys measured (↑ ↓ ← → / MENU-SET / Fn2 / AF-AE / PLAYBACK) | ✅ mask per key |
| ↑/↓ select, SET edits, Fn2 exits back to the firmware | ✅ |
| 4-page paging (←/→) | ✅ |
| Accent colour actually repaints | ✅ by eye + log |
| Edit + write: `NOVAUI.CFG` appears on the card | ✅ file seen on hardware (re-read after re-insertion not re-tested) |

**Not yet verified on hardware**

| Capability | State |
|---|---|
| 6-page menu (28 rows / 121 values) | present since navv4; 745 offline assertions green, but only 4 pages ever ran on the camera |
| `OSDOFF=1` (camera OSD overlay off) | 7/7 offline + navv4's 38 assertions green; never tried on hardware |
| `MUTEKEY=1` (key mute) | navv5's 136 assertions (T1–T6) green; never tried on hardware |
| The two navv4 defect fixes | paging while editing and the first-save default; both fixed, not re-tested on hardware |

## Payload lineage

| Payload | Added over the previous one | Artefact |
|---|---|---|
| `novahold` | English baseline: frozen presentation + NOVA UI (a Chinese variant `NOVAHOLD_ZH` followed) | `artifacts/GX9LDR_NOVAHOLD_ZH.BIN` (196,404 B) |
| `navv2` | value editing + persistence (`NOVAUI.CFG`) | 201,172 B |
| `navv3` | 4 pages + accent colour | 204,448 B |
| `navv4` | 6 pages / 28 rows / 121 values; `OSDOFF`; fixes paging-while-editing and the first-save default | 207,472 B |
| `navv5` | `MUTEKEY` (= navv4 + key mute) | **208,460 B**, sha256 `5c6cc1881c1cd151fce1a929bb4254b4bfa68f34b50c01a8dfaf1ad01747c26c` |

## How it works

```
SD card                    flash (one-time flash)                RAM
┌──────────────┐   ┌─────────────────────────────┐   ┌────────────────────┐
│ GX9LDR.BIN   │   │ 0x0407D030 was: bl 0x0407C8EE│   │ 0x00A13000 payload  │
│ (NOVA + menu)│   │          now: bl 0x03E9F000 │   │                    │
└──────────────┘   │ 0x03E9F000  152 B stub:     │   │                    │
                   │  fs_open→fs_read→check magic│   │                    │
                   │  →cache flush→blx payload   │   │                    │
                   └─────────────────────────────┘   └────────────────────┘
                                  ↑ runs from the firmware's own card-mount callback
```

1. **One-time**: flash a self-built firmware package that changes a single `bl` at `0x0407D030`
   to point at our 152 B stub. The whole image differs from stock by **189 bytes in 4 places**
   (see [`reports/firmware-delta-1.54.md`](reports/firmware-delta-1.54.md)).
2. **Every card insertion**: the firmware's card-mount callback enters the stub, which reads
   `GX9LDR.BIN`, checks the `GXLD` magic, flushes caches and branches into the payload.
   **Any failure falls through to the original function** — the camera behaves exactly as stock.
3. **Display takeover**: the payload hooks the EGL swap funnel at `0x0480A442`, freezes the
   presentation, composites its own frame, and writes back through the caller's `*out`
   (preserving index semantics). On exit it restores the original 4 bytes and invalidates I-cache.
4. **Key mute** (`MUTEKEY=1`): overwrite the 4 bytes at the camera's key-record publisher entry
   `0x041B4EE4` with `01 20 70 47` (`movs r0,#1; bx lr`), so the camera stops stalling on every key.
   Every guard is checked before a single byte is written; all four exit paths restore the original
   4 bytes and flush caches.
5. **Overlay off** (`OSDOFF=1`): a 28 B stub clears `v[8]` of the LCD visibility word
   (`+0x1CC` bit0). `v[7]` is our own frame — **touch it and the screen goes black**.

> **Baseline firmware**: official **Ver.1.5** (2020-07-21). The download `GX9__V15.zip` is
> 100,196,752 bytes; the extracted `GX9__V15.bin` is 102,538,240 bytes,
> sha256 `c08354c9…b801`, with header version word `0x0151` (BCD — an internal 1.5.1 stamp,
> **not** an official "1.51" release). Every change here is a delta against that image.

## Repository layout

```
port/gx9/            payloads and tooling (C + ARM asm + Python tests)
  novahold/          baseline English menu payload
  navv2/             v2: value editing + persistence
  navv3/             v3: multiple pages + accent colour
  navv4/             v4: 6 pages + OSDOFF + both defect fixes
  navv5/             v5: navv4 + MUTEKEY (key mute)
  hookdraw/          diagnostic payload (freeze / damage locator / key capture)
  navlib/            menu library (value store, page definitions)
  nova_ui/           NOVA UI port + Chinese language pack
  cjk/               language pack builder (mklang.py)
kit/                 firmware container tools (decrypt / rebuild / call-site scanner)
tests/               cross-module tests (end-to-end card package, doc-number consistency)
reports/             technical reports (firmware delta, recovery, display chain, collaboration)
docs/                document index (the highlights out of reports/)
artifacts/           released payloads + language pack + example CFG
verify_all.sh        one command to run every gate
```

## Build and verify

Requires clang (ARM target), Python 3, and `unicorn` / `capstone` (offline assertions only).

```sh
sh verify_all.sh                                    # all 22 gates
sh port/gx9/navv5/build_navv5.sh                    # build v5 only (1,390 assertions inside)
sh port/gx9/navv4/build_navv4.sh                    # build v4 only
python port/gx9/hookdraw/test_hookdraw_keycap.py    # 12 assertions for key capture
```

Current state: **22 gates** (incl. `build_navv4.sh` / `build_navv5.sh`; 2 of them are designed to
exit 1 and count as KNOWN). `build_navv5.sh` rebuilds navv5, compares it byte-for-byte with navv4,
and runs both suites (**1,390 assertions**); its output `out/GX9LDR_NAVV5.BIN` is **208,460 B**,
sha256 `5c6cc188…`.

## Putting it on the camera

1. Build navv5 (`sh port/gx9/navv5/build_navv5.sh`) and rename `out/GX9LDR_NAVV5.BIN` to
   `GX9LDR.BIN`; copy it, `NOVAHOLD.CFG` (with `MUTEKEY=1`) and `NOVALANG.BIN` to the card root.
   `artifacts/` holds the previously released payloads and an example CFG for reference.
2. Power on the camera, insert the card — about 5 seconds later the screen becomes the NOVA menu.
3. **↑/↓** select a row, **MENU/SET** enters edit and confirms, **Fn2** or **AF-AE LOCK** exits,
   **←/→** flips pages.
4. Eject the card or power off and everything is restored. The `HOLD` timeout also releases and
   returns to the viewfinder.

> The CFG must stay ≤ 512 bytes (the firmware truncates silently). Filenames must be 8.3.
> `OSDOFF` and `MUTEKEY` both default to 0; change one at a time, and set it back to 0 (or just
> power off) if anything looks wrong.

## Safety design

- **RAM only**: the payload has no flash-write path at all. The `0x70` write command and the
  `0x40000000` address range are hard red lines.
- **Every failure returns**: all three failure branches of the loader stub land on the same exit
  that tail-calls the original function.
- **The flash delta is auditable**: 189 bytes, with a byte-by-byte diff report.
- **Mute touches 4 bytes only**: `MUTEKEY=1` writes just the publisher's entry word, refuses to
  write anything at all if the site is not the expected bytes (different firmware), and on exit
  restores only its own bytes — never someone else's.
- **Bail out rather than guess**: the display hook passes the frame through whenever geometry or
  pixel checks fail.
- **Uninstallable**: flashing the official firmware package removes every change
  (`reports/recovery.md` §4).

## Relationship to the other route

A second, independent route on the same body is
[`FuchaZ/gx9-firmware-lab`](https://github.com/FuchaZ/gx9-firmware-lab) (hot-insert + a self-built
signing chain); we use a card payload. The two sides cross-checked each other's addresses and
byte-level findings: no conflicts.

- **Borrowed** (each checked on our side): ① rewriting the key-record publisher entry `0x041B4EE4`
  to `movs r0,#1; bx lr` makes the camera stop receiving keys — this is navv5's `MUTEKEY`
  (`verify_sites.py` 22/22 PASS); ② the AVIO output path and its structures really exist.
- **Avoided**: replacing the entry of a function whose first 4 bytes are a guard branch
  (`cmp r0,#9` / `bhs` skipped → `tbb` runs off the table) jumps into garbage; writing LUT
  image-segment nodes while the slot is not active (`table[0]==0`) has no effect.
  Full table: [`reports/adopt-or-avoid-2026-12-09.md`](reports/adopt-or-avoid-2026-12-09.md).

## Compatibility and licence

- Target: **DC-GX9 (verified on the China-market unit)**. Other GX-series bodies may work but are
  **unverified**.
- UI layer from [NOVA](https://github.com/frxncyyy/nova) (Commons Clause); the port and its build
  outputs **carry the same licence**, see [`LICENSE-NOVA.md`](LICENSE-NOVA.md).
  **Commercial sale is not permitted.**
- This repository **does not contain** official firmware images, firmware decryption keys, or
  EEPROM/memory dumps.
