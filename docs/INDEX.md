# 文档索引

`reports/` 里报告很多（2026-12-09 时已有 175 份 `.md`），全量目录见 [`reports/INDEX.md`](../reports/INDEX.md)
（那份是 2026-12-06 的版本，只收到当时的 62 份）。这里按主题挑出**最值得先读的 20 份**，
一行一句说明，链接都相对本文件。

> 读之前记住两件事：① 报告是当时写的，**数字以最新产物和最新报告为准**；
> ② 报告里的地址都是**运行时地址**（不是服务地址、不是文件偏移）。

## 固件 / 刷机

| 文档 | 一句话 |
|---|---|
| [upd-format.md](../reports/upd-format.md) | UPD 容器格式逆清：外层头 `0x200` + P-256 签名 + 5 轮 AES-CBC；GX9 35/35 个非空节解密后 SHA-256 全部命中。 |
| [firmware-delta-1.54.md](../reports/firmware-delta-1.54.md) | 我们刷进相机的包与官方 Ver.1.5 的明文逐字节比对：只差 **189 B / 4 处**，第 1 处就是 152 B 的 loader stub。 |
| [loader-hook.md](../reports/loader-hook.md) | 卡挂载回调钩点 `0x0407D030` 的定位过程：4 条独立证据、置信度约 0.9，不是猜的。 |
| [how-nova-install-works.md](../reports/how-nova-install-works.md) | 写给非逆向背景的读者：为什么"卡上放文件就能用"，以及在那之前确实有过一次**可逆**的真刷机。 |

## 显示链路

| 文档 | 一句话 |
|---|---|
| [gx9-screen-spec.md](../reports/gx9-screen-spec.md) | 屏幕硬件核查：后置 LCD 864×480、1:1 无缩放，29 个来源按官方/评测/拆解/固件分级。 |
| [nova-display-port.md](../reports/nova-display-port.md) | 把 NOVA 自己的显示路径移植到 GX9（T130），产出 `nova_min` 诊断载荷。 |
| [hw-flight-2026-12-06.md](../reports/hw-flight-2026-12-06.md) | 六轮真机飞行的现场记录：L1 冻结 → L2 上色 → L3 中文 → L6 满屏，每轮的判据和日志都在。 |
| [latency-2026-12-08.md](../reports/latency-2026-12-08.md) | 交互时掉帧的根因：14 份日志证明 97% 是相机收到按键后自己停帧，载荷每帧只花 209 条指令。 |

## 按键

| 文档 | 一句话 |
|---|---|
| [key-input-gx9.md](../reports/key-input-gx9.md) | 按键扫描结构 `0x062191A8` 与 8 个键位的掩码，7 份真机 dump 逐字节交叉验证，并附 GX80→GX9 的映射依据。 |
| [keyswallow-2026-12-08.md](../reports/keyswallow-2026-12-08.md) | "把键掩码写 0 就同时解决卡顿和叠层"这个方案被否：相机读键不走那个字，写 0 只会让我们自己输入坏掉。 |
| [swallow-study-2026-12-09.md](../reports/swallow-study-2026-12-09.md) | 按键静音研究：发布者入口 `0x041B4EE4`、为什么必须返回 1、邻居字节怎么核 —— navv5 的 `MUTEKEY` 就出自这里（我们复核 22/22 PASS）。 |

## OSD 叠层

| 文档 | 一句话 |
|---|---|
| [osd-plane-off.md](../reports/osd-plane-off.md) | 可见性 applier `0x0407F9AA` 的逐指令结论：怎么只关掉相机的 OSD、同时保住我们自己的帧。 |
| [osd-deep-2026-12-08.md](../reports/osd-deep-2026-12-08.md) | 对焦点网格/四箭头是第 4 块平面，由 `v[8]=0` 单独关掉；`v[7]` 是我们的帧，碰它必黑屏 —— navv4 `OSDOFF` 的依据。 |

## LUT 审计

| 文档 | 一句话 |
|---|---|
| [lut-audit-2026-12-09.md](../reports/lut-audit-2026-12-09.md) | 对另一条路线"实时 LUT"结论的独立审计（用自己的镜像复算）：槽步长写穿 `0x38`、签名闸门、槽未激活三个硬伤。 |

## 协作

| 文档 | 一句话 |
|---|---|
| [collab-2026-12-08.md](../reports/collab-2026-12-08.md) | 给另一条路线的答复包：loader 钩点、交换漏斗、按键结构、面板几何，外加我们踩过的 6 个坑。 |
| [to-them-2026-12-09.md](../reports/to-them-2026-12-09.md) | 回信：`0x0405056C` 的调用者是 28 处不是 25 处、毁机真因是 guard 分支被跳过、LUT 方案的三处纠正。 |
| [adopt-or-avoid-2026-12-09.md](../reports/adopt-or-avoid-2026-12-09.md) | 借鉴 / 规避对照表：借他们的"结果"（按键静音、AVIO 路径），避他们的"方法"（钩函数入口、不验激活就写）。 |

## 救回

| 文档 | 一句话 |
|---|---|
| [recovery.md](../reports/recovery.md) | 救回手册：先分三种"坏"（载荷 HANG / 屏坏 / 起不来），再按置信度选路径；每条都标了实测还是推断。 |

## 菜单载荷

| 文档 | 一句话 |
|---|---|
| [nav-pages.md](../reports/nav-pages.md) | 多页数据模型：4 页 / 17 行 / 76 值，标题、行、值、帮助文字的来源都写清了（navv4 扩到 6 页的基础）。 |
| [nav-v2-plan.md](../reports/nav-v2-plan.md) | v2 集成方案：编辑 + 持久化 + 多页三个模块怎么接、5 处补丁、真机验收步骤。 |

---

- 想按时间顺序看发生了什么：根目录 [`CHANGELOG.md`](../CHANGELOG.md)。
- 想看当前状态与还没做完的事：根目录 [`CURRENT.md`](../CURRENT.md)。
- 报告里的历史数字互相打架时，以最新报告 + 磁盘上的产物为准；`reports/INDEX.md` §10 有一张
  "同一指标、不同数字"的对账表，可以对照着看。
