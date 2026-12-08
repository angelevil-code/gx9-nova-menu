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
改值并持久化、多页切换与强调色。运行时**不写 flash**、不改固件、不碰 EEPROM：
所有代码都从 SD 卡读进 RAM，关机或拔电池即完全恢复。

## 现在能做什么

| 能力 | 状态 |
|---|---|
| 全屏接管相机屏幕（864×480，右侧 144 px 填背景） | ✅ 真机验证 |
| 中文界面（自造语言包，逐字号打包字形） | ✅ 真机验证（逐像素 0 差异） |
| 上下选行 / MENU 确认 / 退出键回固件 | ✅ 真机验证 |
| 改值 + 保存到卡（`NOVAUI.CFG`），重插后仍生效 | 离线门禁全绿，待一次真机确认 |
| 4 页 + 强调色真变色 | 离线门禁全绿，待一次真机确认 |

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
  hookdraw/          诊断载荷（冻结 / 损坏定位 / 按键捕获）
  navlib/            菜单库（值存储、页面定义）
  nova_ui/           NOVA 界面移植 + 中文语言包
  cjk/               语言包打包器（mklang.py）
kit/                 固件容器工具（解密 / 重建 / 调用者扫描）
tests/               跨模块测试（卡包端到端、文档数字一致性）
reports/             技术报告（固件差量、救回手册、显示链路、协作记录）
artifacts/           构建产物（可直接放卡的载荷 + 语言包 + CFG 示例）
verify_all.sh        一条命令跑全部门禁
```

## 构建与验证

依赖：clang（ARM 目标）、Python 3、`unicorn` / `capstone`（纯离线断言）。

```sh
sh verify_all.sh                                    # 全部门禁
sh port/gx9/navv3/build_navv3.sh                    # 只构建 v3
python port/gx9/hookdraw/test_hookdraw_keycap.py    # 按键捕获 12 条断言
```

当前：**17 项 PASS + 2 项 KNOWN + 0 FAIL**。

## 放到相机上

1. 把 `artifacts/GX9LDR_NAVV3.BIN` 改名为 `GX9LDR.BIN`，连同 `artifacts/NOVAUI.CFG` 放到卡根。
2. 相机开机 → 插卡 → 约 5 秒后屏幕换成 NOVA 菜单。
3. **↑/↓** 选行，**MENU/SET** 确认，**Fn2** 或 **AF/AE LOCK** 退出。
4. 取卡 / 关机即恢复；`HOLD` 超时（默认 60 秒）也会自己退出。

> CFG 必须 ≤ 512 字节（固件会静默截断），文件名用 8.3。

## 安全设计

- **只写 RAM**：载荷没有任何 flash 写入路径；`0x70` 写命令与 `0x40000000` 地址是红线。
- **失败必返回**：loader stub 三条失败分支全部落到同一出口，尾调用原函数。
- **改动可对账**：闪存只改 189 B，有逐字节 diff 报告可核对。
- **校验不过就放行**：显示钩子在几何/字节校验失败时立即放行，不当场"猜"。
- **可卸载**：刷回官方固件包即清除全部改动（`reports/recovery.md` §4）。

## 兼容与许可

- 目标机型：**DC-GX9（国行实测）**；同代 GX 系可能适用但**未验证**。
- 界面层来自 [NOVA](https://github.com/frxncyyy/nova)（Commons Clause），移植代码与产物
  **沿用同一许可**，见 [`LICENSE-NOVA.md`](LICENSE-NOVA.md)。**禁止商业售卖**。
- 仓库**不包含**官方固件镜像、固件解密密钥或 EEPROM/内存转储。

同一台机器上的另一条独立技术路线：[`FuchaZ/gx9-firmware-lab`](https://github.com/FuchaZ/gx9-firmware-lab)
（热插卡 + 自建签名链）。两边的地址、锚点与字节结论已交叉验证，0 冲突。

---

# English

This project takes over the camera's own display (864×480 panel, 1:1, no scaling) with the
[NOVA](https://github.com/frxncyyy/nova) UI, with a Chinese localization, row navigation,
value editing that persists, multiple pages and accent colours.

It **never writes flash at runtime**, never patches the firmware in memory, and never touches
EEPROM: everything is loaded from the SD card into RAM. Power the camera off and nothing remains.

## What works

| Capability | Status |
|---|---|
| Full-screen takeover (864×480, right 144 px filled) | ✅ verified on hardware |
| Chinese UI (custom language pack, per-font glyph packing) | ✅ verified (0-pixel oracle diff) |
| Row navigation / MENU confirm / exit key back to firmware | ✅ verified |
| Edit values + save to card (`NOVAUI.CFG`), survives re-insertion | gates green, one hardware run pending |
| 4 pages + accent colour actually repaints | gates green, one hardware run pending |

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
  hookdraw/          diagnostic payload (freeze / damage locator / key capture)
  navlib/            menu library (value store, page definitions)
  nova_ui/           NOVA UI port + Chinese language pack
  cjk/               language pack builder (mklang.py)
kit/                 firmware container tools (decrypt / rebuild / call-site scanner)
tests/               cross-module tests (end-to-end card package, doc-number consistency)
reports/             technical reports (firmware delta, recovery, display chain, collaboration)
artifacts/           build outputs (ready-to-use payloads, language pack, example CFG)
verify_all.sh        one command to run every gate
```

## Build and verify

Requires clang (ARM target), Python 3, and `unicorn` / `capstone` (offline assertions only).

```sh
sh verify_all.sh                                    # every gate
sh port/gx9/navv3/build_navv3.sh                    # build v3 only
python port/gx9/hookdraw/test_hookdraw_keycap.py    # 12 assertions for key capture
```

Current state: **17 PASS + 2 KNOWN + 0 FAIL**.

## Putting it on the camera

1. Rename `artifacts/GX9LDR_NAVV3.BIN` to `GX9LDR.BIN` and copy it with `artifacts/NOVAUI.CFG`
   to the card root.
2. Power on the camera, insert the card — about 5 seconds later the screen becomes the NOVA menu.
3. **↑/↓** select a row, **MENU/SET** confirms, **Fn2** or **AF/AE LOCK** exits back to the firmware.
4. Eject the card or power off and everything is restored. The `HOLD` timeout (60 s default) also exits.

> The CFG must stay ≤ 512 bytes (the firmware truncates silently). Filenames must be 8.3.

## Safety design

- **RAM only**: the payload has no flash-write path at all. The `0x70` write command and the
  `0x40000000` address range are hard red lines.
- **Every failure returns**: all three failure branches of the loader stub land on the same exit
  that tail-calls the original function.
- **The flash delta is auditable**: 189 bytes, with a byte-by-byte diff report.
- **Bail out rather than guess**: the display hook passes the frame through whenever geometry or
  pixel checks fail.
- **Uninstallable**: flashing the official firmware package removes every change
  (`reports/recovery.md` §4).

## Compatibility and licence

- Target: **DC-GX9 (verified on the China-market unit)**. Other GX-series bodies may work but are
  **unverified**.
- UI layer from [NOVA](https://github.com/frxncyyy/nova) (Commons Clause); the port and its build
  outputs **carry the same licence**, see [`LICENSE-NOVA.md`](LICENSE-NOVA.md).
  **Commercial sale is not permitted.**
- This repository **does not contain** official firmware images, firmware decryption keys, or
  EEPROM/memory dumps.

A second, independent research route on the same body — hot-insert plus a self-built signing
chain — lives at [`FuchaZ/gx9-firmware-lab`](https://github.com/FuchaZ/gx9-firmware-lab).
Both sides cross-verified their addresses, anchors and byte-level findings: zero conflicts.
