# FuchaZ/gx9-firmware-lab 今日 27 个 commit 全读（2026-12-09）

> 采集窗口：2026-12-09 00:00Z – 15:05Z（本报告截止）
> 对象：`FuchaZ/gx9-firmware-lab` `main`，HEAD `1efef2faa`（14:27:36Z）
> 方法：`api.github.com` 列 commit（27 条）+ 全量 `git clone`（仓库仅 1.7 MB，避免逐文件 API 限速）+ 逐日志/逐文档读 + 自己的离线复算
> 证据分级：**A** = 我本轮直接读到的日志/字节/文件 · **B** = 多源互证但未独立复算 · **C** = 单方声称 · **未证** = 无证据，不写成结论
> 纪律：**只新建本报告**（及 `out/fuchaz-latest/` 下的只读缓存与复算脚本）；未改代码、`_todo.json`、`CURRENT.md`、卡包。

---

## 0. 一页纸

1. **27 个 commit 核实无误**：HEAD `1efef2fa`，最后一条提交 14:27:36Z；上一轮我们只读到 `e6eb72a`，因此今天**实质新读 21 条**（20 条凌晨批次 01:13–08:19 + 1 条 14:27 新证据 `1efef2f`），另加 12:02 的 chore `2c91d1f`。
2. **今天最硬的真机结果**：`1efef2f` 把 Cb/Cr 修正表（`cef15d2a…`）上机，`PANA4263` 木桌从蓝恢复暖橙。**但这条用的是 `flags=0x05`**（日志 `apwflags=5`），按上游 NOVA 代码与第三方 14:55Z 的 GX9 A/B，**0x05 只走 Cb/Cr、跳过 Y** ⇒ 他们验证的是**色度**，不是完整 LUT。**这是今天最重要的一条冲突。**（Muyky 14:55Z 已用 0x05/0x07 真机 A/B 定案 0x07，并明说我们的分析帮他们修掉一个潜伏 bug。）
3. **727/729 节点序：我们错了，他们对**。我们的 727/729 是拿 **打包后的 729×4 输出**和 **打包前的 729×3 源序**比，属于跨阶段比较；FuchaZ 的源表布局与 NOVA `cube.c` 完全相同，运行时又走 NOVA 8 子格打包。真机暖橙也反证了错位不存在。**必须撤回**，而且我们自己的 `navv13` 里也埋了同一个错误断言（见 §6.2）。
4. **他们今天踩的新坑比新功能多**：把 `0x8405056C` 函数入口换掉 → 相机自己关机 / 死机（两次）；builder 钩点根本不跑；BL 编到 `0x84758000` 成了 2.15 GB 偏移；kind=1 槽全是垃圾；CFG 超 1023 B 被截断；`LUTKEEP=1` 关机不清、只有拔电池能清。这些每条都直接适用我们。
5. **采纳情况：四条主建议（L2 / SMP / 节点序 / flags）里只落实 1 条** —— SMP 广播 I-cache **采纳**；另外签名 shadow 语义与 `r0+0x14E4` 两条也**采纳**（这两条主要来自 Muyky 的信息、我们复核转述）；L2 分派器**他们本来就有**（navv10 用 `p_call(0x04270043)`），我们给的 6 个坑还没进树；节点序**没采纳（正确）**；`flags=0x07` **没采纳（错误）**。
6. **navv10/navv11 只是计划**：他们要把 LUT 塞进**我们的 navv10**（新建 navv11 = navv10 + LUT），5 步移植、relay `0x04758010`、不改 navv10 本体；**没有代码、没有构建、没有上机**。且**名字与我们的 navv11（页 9）撞车**。
7. **我方 15:04Z 已在同一 issue 回帖**：更正 `ui_wake` 的 `0xE8003`→`0xE8004`（B 级），并附页 0 四行的根因（item `0x7C`/`0x07`/`0x36`/`0x1A`）。**还差两条 P0**：撤回 727/729、让 FuchaZ 用 flags 0x07 重飞（见 §6.3）。

---

## 1. 时间线（27 条，UTC）

| # | UTC | commit | 一句话摘要 | 性质 |
|---:|---|---|---|---|
| 1 | 01:13:44 | `87b6bd0` | 忽略 `tmp/`、`out/keyswallow/` 等会话草稿目录 | 杂务 |
| 2 | 01:13:44 | `a9f880f` | 夜间静态分析归档：按键 3 轮、camset 6 轮、页/面板与 A/C 集成计划 | 离线 |
| 3 | 01:13:45 | `7263531` | P-1 触摸移植交付：16 B 跳板、`touch_own.c`、`code_patch` 33 条主机断言、槽归属 patch + 测试 PASS | 离线 |
| 4 | 01:13:45 | `1521fdc` | 夜间总结 + 当天上机检查清单 | 文档 |
| 5 | 01:15:52 | `e64960c` | 把 gx9-nova-menu 工作导成 patch 系列（基线 `18e93af`，0001–0004） | 补丁 |
| 6 | 01:15:52 | `6c6b347` | README 升到 NAVV5（12 页 / SWALLOW / cp_patch / C 状态） | 文档 |
| 7 | 01:35:22 | `ecaa906` | **NAVV5 12 页真机确认**：`pages=12 pagesw=19 page=9`，60.2 s，`intact=45/46` | **真机** |
| 8 | 01:42:45 | `c134f2f` | **SWALLOW=3 真机**：按键静音 `kswinst=1`；触摸签名被拒 `kswst=0x43`；12 页仍通 | **真机** |
| 9 | 02:12:29 | `44461a8` | 裁到 10 页 + 修触摸签名 + AWAY 常驻；导出 0005–0007；两份并行会话报告 | 补丁/文档 |
| 10 | 02:12:42 | `e9a7f41` | 钉住裁页后出货哈希：211,564 B `2eacb316` | 文档 |
| 11 | 03:49:59 | `645c73e` | LUT 页 + IP 钩集成（`navv6-LUT` 213,188 B `f7214876`）；11 页真机，图像钩待测 | 真机+构建 |
| 12 | 05:24:00 | `42c3ef3` | **LUT 根因：钩错站点，不是硬件限制**；builder 不跑、kind=1 垃圾、BL 别名 2.15 GB | **真机** |
| 13 | 05:37:50 | `6099fc6` | 结论“GX9 上 LUT 图像应用够不着”——lookup 钩点让相机自己关机 | **真机** |
| 14 | 05:51:34 | `8cb6fe3` | 三飞收尾：2a 菜单没起来、3a 读卡后关机、3b 读卡中死机（拔电池） | **真机** |
| 15 | 05:56:56 | `18c3a10` | 更正复盘：区分“已证”与“仍未证”；3b 不是“无栈”，只排除了 C 计数器 | 文档 |
| 16 | 06:12:44 | `e747d2b` | Luminol(S5) 研究：**钩单条 BL 调用点，绝不钩函数入口**；GX9 的 `lv_lut_apply` 仍未定位 | 离线 |
| 17 | 06:16:47 | `39aa155` | **GX9 的 LUT apply 在 AVIO 输出路径**，不在 builder；给出 `0x83F6FA42→…→0x8403E990` 链 | 离线 |
| 18 | 06:56:26 | `8442bbc` | 进度快照 + 0008 AVPROBE（只读 `avio+0x13c/+0x140`、槽表、image mode/签名） | 文档 |
| 19 | 07:48:42 | `1a9ef0a` | 事实版更新：`LUTWRITE=1` 写 kind=0 成功但全局表仍 0、画面无 LUT；`LUTWRITE=2` 已建 | 真机+文档 |
| 20 | 08:19:21 | `03c108b` | 重整文档树 + 修正：apply 调用点 `0x8403F31E/0x8403F7B6`、`avio+0x138`、stride `0x210C`、`flags 0x07` | 文档 |
| 21 | 12:02:55 | `2c91d1f` | 忽略大体积相机检查截图 | 杂务 |
| 22 | 12:02:55 | `fb3b432` | 状态到 Flight 2B3b：F2B2 预览 + `PANA4258` JPEG 蓝；F2B3 REFUSE（cfg=23 + `why=0x16`） | **真机** |
| 23 | 12:02:56 | `b77dbd2` | natmenu/UI-task 分析 + LUT 路线复盘；ECDSA 验签失败更正保持 | 离线 |
| 24 | 12:02:56 | `574e463` | 归档 Flight 0/2A/2B/2B2/2B3 日志 + JPEG 颜色证据（4258 蓝 / 4260 原图） | 证据 |
| 25 | 14:09:05 | `bb6d42a` | **Cb/Cr 根因**（脚本轴对调，15/15 逐字节复现）+ **navv10 集成计划** + 2B3b 更正 | 离线 |
| 26 | 14:14:54 | `e6eb72a` | 修 `cube2novaluts.py` 的 Cb/Cr 轴并重生成表（新表 `cef15d2a…`；离线测试 PASS） | 离线 |
| 27 | 14:27:36 | `1efef2f` | **修正表真机验证**：`PANA4263` 木桌暖橙；`apwflags=5`、`apsel=3`；菜单仍 REFUSE | **真机** |

> 说明：07–11、19、22、24、27 有对应 `out/hwlogs/20261209/*.LOG` 或 JPEG；12–14 的三次失败飞行只有文档记录（原始 LOG 未归档到公开仓库）；其余为文档/离线/补丁。日志文件与 commit 的对应关系见附录 A。

---

## 2. 新验证了什么（真机 / 离线分开）

### 2.1 真机（有日志或照片）

| # | 验证项 | 证据（A 级） | 结果 |
|---|---|---|---|
| L1 | NAVV5 12 页菜单 | `NAVV5-12pages-SW0.LOG`：`pages=12 pagesw=19 page=9 frames=373 held_ms=60216 intact=45/46` | 12 页/61 行可达；60 s 保持 |
| L2 | SWALLOW=3 按键静音 | `NAVV5-12pages-SW3.LOG`：`kswinst=1 kswq=1 kswl=0`；矩阵串键消失 | 按键侧成立 |
| L3 | 触摸签名 | 同上：`kswst=67`（`0x43`） | 构造器签名被拒；触摸未隔离 |
| L4 | 裁 10 页 + 触摸签名修复 | `NAVV5-trim-SW3-kw3.LOG`：`pages=10 pagesw=48 kswinst=3 kswst=0 intact=174/175 held_ms=60027` | 10 页/46 行；按键+触摸隔离都成立（AF 框行为未复验） |
| L5 | LUT 页 | `navv6-LUT` 11 页/47 行/432 值；Off + 15 个 LUT，可选可存 | 菜单层成立 |
| L6 | `LUTWRITE=2` 写 kind=1 槽 | `LUTWRITE2-086a1c62.LOG`：`lw2=1 lw2mode=7 lw2avg` 全 0，`intact=41/41` | 槽内 section 能活，但全局表仍 0、无 LUT |
| L7 | Flight 0 只读 AVIO 探针 | `FLIGHT0-5ec62ebd.LOG`：`when=final` 时 `av138=0 avsrc=0 avalt*=0` | final 快照被清零，不能判 live 路径 |
| L8 | Flight 2A 入口只读钩 | `FLIGHT2A-3349ca0a.LOG`：`apcalls=269 aplr=0x0403F323 apsec=0x0738E50C apunit=0` | 实际走 dispatcher；kind=0 slot 0 |
| L9 | Flight 2B 写入 | `FLIGHT2B-80352f11.LOG`：`apcalls=171 apwrite=171 apwflags=7 apsel=1 apsec=0x0739AB54` | 写路径工作；表选错（table 1） |
| L10 | Flight 2B2 出图 | `FLIGHT2B2-76bc4bfe.LOG`：`apcalls=489 apwrite=489 apwflags=7 apsel=3 apsec=0x0739CC60`；`PANA4258` 蓝 | **预览 + JPEG 都出 LUT**（但表是错的） |
| L11 | Flight 2B3 REFUSE | `F2B3-REFUSE-9f20d762.LOG`：`cfg=23 why=0x16 lutapply=0` | CFG 被截断，没装上钩 |
| L12 | Flight 2B3b 短 CFG | `cfg=25 apst=0 apsel=3 luton=1`，菜单仍 REFUSE；`PANA4261` 蓝 | 钩子在守卫前装上并被 `LUTKEEP=1` 保留 |
| L13 | 修正表上机 | `LUT-FIX-cef15d2a.LOG`：`cfg=25 apcalls=2 apwrite=2 apwflags=5 apsel=3 apu0=2 apu1=0`；`PANA4263` 暖橙 | **色度恢复正常**（Y 是否过表见 §5.2） |
| L14 | 三次错误钩点的后果 | 2a 菜单没起来；3a 读卡后关机；3b 读卡中死机 | 入口替换 `0x8405056C` 不可用 |

**关键更正（他们自己做的，值得肯定）**：F2B2 的 `PANA4258` 在电脑上直接看就是蓝的 ⇒ “JPEG 没生效”是看错了 `PANA4260`（F2B3 无钩），已撤回。这条证据纪律是对的。

### 2.2 离线（今天做完但没上机）

| 项 | 内容 | 证据等级 |
|---|---|---|
| Cb/Cr 根因 | `cube2novaluts.py:126-127` 把 `cb` 用了 `icr`、`cr` 用了 `icb`；15/15 个源 `.cube` 的输出与卡上表逐字节相同；修正后恰为现表的色度轴转置 | **A**（可复算） |
| 修正表 | 33,188 B / `cef15d2a…`；`tools/test_novaluts_cbcr.py` PASS（暖/冷/中性节点）；与 `cube2gx3.build_table(clip=True)` 最大差 2 个 6-bit 码 | **A**（离线） |
| 触摸签名缺陷 | `KSW_TOUCH_SIG3=0xF0064604` 含 `bl` 的第一半字；callee 移动 590 B 就换 imm10 ⇒ 构造器字节不变也会失配。改为 entry + 邻字 + 窗口内扫 `0x0102EBA9` | **A**（代码/反汇编） |
| AVIO 路径 | `0x83F6FA42/0x83F6FB14 → … → 0x8403EE68 → 0x8403E990(image+0x14E4) → 0x8403E87E → 0x84040D18 → 0x84046828 → 0x85EEE9FC` | **A**（反汇编） |
| navv10 三卡计划 | 探针 v3 安全 → 设置读取 → navv10 真读写；同一张卡依次替换；PTP `gphoto2 --list-all-config`（只读，10 min） | 计划 |
| f2b × origin/main 合并 | 3 个冲突文件（`navanav.c` 2 处、`check_navv4.py`、`v4-edits.patch`）；LUT 文件零冲突；本轮只保住 navv4 LUT，不带进 navv10 | 计划 |
| navv11 移植 | navv10 + LUT；新建 worktree/branch；中继 `0x04758010`；5 步：基线 → 纯拷贝 cmp → 只读 → 写 → 页 0 集成 | 计划 |
| P-1 触摸移植 | 16 B 跳板 `0x03E9F0E4`、`touch_own.c`、`code_patch` 33 断言、ARM 零警告 | 离线 PASS |
| ECDSA 更正 | 验签失败**是致命的**；旧“三条路都汇到 `0x04027854`、失败不阻止安装”撤回；本项目 `0x0152` 走 `policy==1` 旁路 | **A**（反汇编） |

### 2.3 commit 之后的新证据（Muyky，14:55Z，issue #1）

> 这不是 commit，但发生在 `1efef2f` 之后，直接决定 §5.2 的结论，必须单列。

Muyky 在 **DC-GX9 v1.5 真机**上把 `sec[4]` 从 `0x05` 改到 `0x07` 做了对照实拍：

- `0x05`：**只走 Cb/Cr 色度，亮度 Y 完全跳过**；
- `0x07`：Live View + 静态 JPEG **完整 Y+Cb+Cr 3D LUT**；
- 实证用的是重度抬黑 LUT（PX-100UV+ Cold ++，中性灰 9 阶 `Y=[26,26,28,31,35,42,47,49,51]/63`）与 X-T3 Classic Chrome：`0x05` 下黑位始终纯黑，`0x07` 下抬黑/暗部反差立刻出现。

这条与两条独立证据一致：① 我们的反汇编（`0x8403E990` 拆 bit0/bit1/bit3，`0x840466C4` 拼 `b0|b1<<1|b0<<2|b3<<3`）；② 上游 NOVA `repo/developer/src/feat.c:918` 的原注释：**“absolute output: with 0x05 the camera applies only the chroma part (hardware result)”**。⇒ **`flags=0x07` 定案；`0x05` 不是完整 LUT。**（B→A 级：第三方的真机 A/B + 两处独立源码/反汇编）

---

## 3. 他们踩的新坑（每条对我们都有警示）

| # | 坑 | 他们的代价/证据 | 对我们的具体含义 |
|---|---|---|---|
| 1 | **替换共享热函数 `0x8405056C` 的入口** | 3a 读卡后相机自己关机；3b 纯汇编不调 C，仍在读卡中死机（拔电池） | 绝不钩函数入口。Luminol 的做法与我们 navv13 一致：**只钩单条 `bl`**（`0x0403F31E` / `0x8403F7B6`） |
| 2 | **钩 builder `0x841BAFC0`** | `lutcalls=0`：菜单占屏时 builder 根本不跑（只在 event `0x304`） | 地址表的 GX80 标签不可信，必须核对 BL 目标；钩点要选每帧都会走的 apply |
| 3 | **BL 别名/范围算错** | `0x041BAFC0 → 0x84758000` 解出 2.15 GB，`lutst=-2`；h2 的 bit12 恒 1 | 我们的跳板/relay 也要按 `0x04` linked alias 核对，不能拿 `0x84` 当目标 |
| 4 | **kind=1 槽是垃圾** | `lutrb=0xFF57ECE1`、`lutfind=0xFFFFFFFF`（前 8 槽），unit=`0x3776FB70` | 只写 hook 实际拿到的 `r0`（kind=0 的 live section），不盲写 kind=1 |
| 5 | **硬编码槽号会失效** | live section 在 2A/2B/2B2/LUT-FIX 分别是 kind=0 slot 0/6/7/1（`0x0738E50C / 0x0739AB54 / 0x0739CC60 / 0x07390618`） | `LUTWRITE=1` 写死 slot 0 对上机无效；必须以 `r0` 为准 |
| 6 | **签名相同会跳过重传** | 固定 8 B 签名：换表后签名不变 ⇒ 固件认为“已应用”，新节点不重传；只能改签名或拔电池 | 每次换表必须换 serial（我们 navv13 已是 serial）；测试卡要写明“换表先拔电池” |
| 7 | **固件每次 apply 前把 mode 重置为 0** | `apwrite=apcalls`（171/171、489/489） | 一次性写无效；钩子必须常驻（`LUTKEEP`/`AWAY`），且要设计生命周期 |
| 8 | **`LUTKEEP=1` 关机不清** | 拔卡、关机重启后 LUT 仍在；**拔电池约 10 s** 才恢复 | 测试模式必须写清“拔电池恢复”；日常卡不能带 `LUTKEEP=1` |
| 9 | **CFG 超过单次读入上限被截断** | F2B3：长注释导致 `cfg=23`，`LUTAPPLY`（offset 1018）被切；`cfgbuf[1024]` / `p_file_read(..., 1023)` | CFG 短、LF、别留长注释；我们 navv5 是 `cfgbuf[512]`，上限更小（511），更要短 |
| 10 | **触摸签名把 BL 半字当身份** | `KSW_TOUCH_SIG3=0xF0064604` 含 `bl` 的 imm10；callee 移 590 B 就失配（`kswst=0x43`） | 自校验/签名不要包含可重定位的 BL 字；用 entry + 邻字 + 窗口内扫稳定指令 |
| 11 | **恒等/对称回归抓不到 Cb/Cr 轴错** | 15 张表全错但旧测试全 PASS；蓝桌才发现 | 必须加**非对称色度**断言（暖节点 Cb<32, Cr>32；冷节点相反）；我们 navv13 的 39 条格式断言里要有这一条 |
| 12 | **看图看错文件导致错误结论** | 把 `PANA4260`（无钩）当成 F2B2 的 JPEG，得出“JPEG 未生效”，后被 4258 推翻 | 证据必须带文件名/时间/EXIF；同一场景、同一张卡对比 |
| 13 | **`why=0x16` 守卫是“一次性采样”** | 2B3/B3b/LUT-FIX 连续 REFUSE；`SETTLE=8000` 后 `waited=0` 直接判 | **这是我们的守卫代码**；`SETTLE` 只是延时，不是重试。见 §6.1 |
| 14 | **`apu1=0` 不能证明 still 路径** | LUT-FIX 只有 `when=install` +57 ms 的日志，`apu0=2 apu1=0` | 只证明开头两次 apply 都是 unit 0；JPEG 是否走 unit 1 需要 `when=final` 日志 |

---

## 4. 他们有没有采纳我们的建议

| 我们的建议 | 是否采纳 | 证据 | 备注 |
|---|---|---|---|
| **SMP 广播 I-cache**（`DCCMVAC + ICIALLUIS + ICIALLU + BPIALLIS + BPIALL`，关中断包住“写+失效”） | ✅ **采纳** | 10:16Z 回复明确“会换”；Flight 2B 起 `代码 patch/relay 改用 SMP 广播 I-cache 同步`（PROGRESS §1.13/§2.4）；`p1-touch/code_patch.c` 也有 all-core 序列 | 他们此前承认只用 `0x043269A0`（只失效本核） |
| **签名语义**（`0x423C628`：0=相同/1=不同；不同才把 8 B 拷 shadow；shadow=上次已应用；忽略 byte 3） | ✅ **采纳** | Flight 2B `apwsig=0x00CD204F` vs `apsh0=0x00CD204E`（byte0 不同）；文档明确“不能把 shadow 复制进 section” | 这是他们今天能出图的前提之一 |
| **section 基址用 `r0 = image+0x14E4`，不按 `+0x205C` 硬编码** | ✅ **采纳** | 10:16Z 回复“以 r0 为准”；PROGRESS §1.16 采用 | 与 Muyky 的更正一致 |
| **L2 提交分派器 `0x04270042` + `G_BLOCK` + 每页 commit 表** | 🟡 **本来就有 / 未新增采纳** | navv10 早就用 `p_call(0x04270043)`（`analysis-navv10-integration` §1）；我们 14:28Z 给的 6 个坑（行表必须是该页的、level 必须 2、未实现 case 静默成功、返回值无意义、level 0 不读值、闸门查 state==4）**没有对应 commit** | 他们自己新做的是**另一条路**：上游 natmenu 的 `p_ui_call` 排 job 进 UI 任务（PROGRESS §1.9/§1.11），不是直调分派器 |
| **节点顺序 727/729** | ❌ **没采纳** | 无回应、无修复；HEAD 仍是 `1efef2fa` | **这条是我们错**，见 §5.1；他们不采纳是正确的 |
| **`flags` 用 `0x07`** | ❌ **FuchaZ 没采纳** | F2B3b/LUT-FIX 用 `0x05`（`apwflags=5`）；只有 F2B/F2B2 用过 `0x07`（当时表是错的） | **这条是我们对**，见 §5.2；Muyky 14:55Z 的真机 A/B 已定案 |
| （第三方）**`flags` 用 `0x07`** | ✅ **Muyky 采纳并真机验证** | 14:55Z 留言明说“帮我们修掉潜伏 bug”；给出 0x05/0x07 对照数据 | 我们的分析在第三方落地了 |
| （反向）`ui_wake`：UI 任务阻塞在 `msg_recv(0xC1,sp,-1)`，必须投 `{0xC1,0xE8,0xE8003,0,0}` | ✅ **我们采纳了他们的，但 15:04Z 又更正了字节** | 我们 14:28Z 评论明确“会照做”；15:04Z 我们在同一 issue 回帖：固件 `0x03F6D638` 实际写的是 **`0xE8004`**，`0xE8003` 只是 `0x03F6D5C2` 的分派比较常量（B 级，unicorn 复算） | 双向交流里这是唯一一条我们拿到的实质新东西；但按“与固件逐字节一致”的口径，块里该用 `0xE8004` |
| （双向）我们替他们复核了 UI 钩的 BL `0xF534F3EA` 与 12 B relay | 已给结论，**未见回应** | 14:29Z 评论；他们无新 commit | 他们也没提出异议 |

**净结论**：4 条主建议里，**SMP 采纳、L2 本来就有、节点序不采纳（正确）、flags 不采纳（错误）**。不算“听劝”，但关键的安全项（SMP/签名/`r0`）都落实了。

---

## 5. 与我们冲突的结论（不调停）

### 5.1 节点顺序 727/729：**他们对了，我们错了——撤回**

**我们 14:27Z 的说法**：`cube2novaluts.py` 的轴主序与 NOVA `lut3d_pack` 的 8 子格序“727/729 个节点不同，不是舍入误差”。

**这是错的，原因是我们把两个阶段当成同一层比较：**

| 阶段 | 产物 | 大小 | 谁产生 |
|---|---|---|---|
| A. `cube2novaluts.py` | **未打包**的 729×3 B 源表，索引 `(iy*9+icb)*9+icr`，字节 `[Y,Cb,Cr]` | 2,187 B/表（`NOVALUTS.BIN` 15×2187 + 头 = 33,188 B） | 他们的 Python |
| B. `lut3d_pack` / 他们的 writer | **已打包**的 729×4 B 子格序（`grp_order={0,4,1,2,5,6,3,7}`） | 2,916 B | 固件/载荷里的 C |

拿 B 和 A 逐位置比，必然 727/729 不同（子格重排就是把源节点换位置）。这不说明 A 错。**正确的比较是**：同一张 2,187 B 源表分别喂给两家的 packer，比 2,916 B 输出。NOVA 的 `cube.c` 与 `cube2novaluts.py` 的源序**逐字相同**：

- `repo/developer/src/cube.c:87` `node_rgb(i)`：`icr=i%9, icb=(i/9)%9, iy=i/81` ⇒ 索引 `(iy*9+icb)*9+icr`；
- `cube2novaluts.py` docstring 与 `out[3*n+…]`：同一索引、同一 `[Y,Cb,Cr]` 字节序；
- 他们的 writer 文档写“`nav_lut_apply()` 的节点写入（`sec+0xC`，**8 组**）”；f2b 源码未公开，但按文档 + 真机端到端结果是走 NOVA 子格打包（未逐行读，见 §7）。

**真机也反证**：如果 727/729 真错位，换成非对称胶片 LUT 后画面不可能回到“暖橙”，只会是随机错色。`PANA4263` 暖橙 ⇒ 端到端顺序一致。

**我们的复算**（`out/fuchaz-latest/verify_nodeorder.py`）：
- `packed-vs-unpacked positional diff = 727/729`（复现我们当时的数）；
- `source-index identity (i,k,j)=(Y,Cb,Cr) = True`（packer 读的源索引就是 Python 写的那个）。

**结论**：**我们错，他们不需要改任何东西。** 而且我们自己的 `port/gx9/navv13/test_lut3d_pack.py` 里 `third_party_pack()` 还在用同一个“把源序当打包序”的稻草人，并断言 `>600/729`——**这是必须马上修的**（见 §6.2）。Muyky 14:55Z 的留言也重复了这个误解（“再加 8 子格重排”），但 FuchaZ 的 writer 本来就是 8 组，所以对他们是空建议。

### 5.2 `flags` 0x05 vs 0x07：**我们对了——0x05 只出色度，0x07 才是完整 LUT**

证据三条独立线：

1. **反汇编（我们）**：`0x8403E990` 把 `[r4,#4]` 拆成 bit0 / bit1 / bit3（bit2 从不读）；`0x840466C4` 拼 `control = b0 | b1<<1 | b0<<2 | b3<<3` 写 `0x7C028E00`。0x05 与 0x07 只差 bit1。
2. **上游代码（NOVA）**：`repo/developer/src/feat.c:918` 原注释——“absolute output: **with 0x05 the camera applies only the chroma part (hardware result)**”；Live LUT 固定 `lut_flags = 7`；`DEVELOPERS.md §5.5` 也写 “mode 7, flags 0x07 absolute”。
3. **真机 A/B（Muyky，14:55Z，GX9 v1.5）**：0x05 黑位不动（Y 跳过）；0x07 抬黑/暗部反差在取景和 JPEG 都出现。用重度抬黑 LUT 做的对照，正是“决定性测试”。

> Muyky 在同一条留言开头明说：“这轮讨论里关于 `flags=0x05` vs `0x07` 的细节直接帮我们修掉了一个潜伏好几个版本的隐藏画质 bug。” ⇒ **我们 13:55Z 的分析被第三方 GX9 真机采纳并验证**（FuchaZ 没有采纳，见下）。

**FuchaZ 今天的状态**：

- F2B/F2B2 用 `0x07`（`apwflags=7`），但表是错的（Cb/Cr 对调），所以只看到“蓝”；
- F2B3b/LUT-FIX 改用 `0x05`（`apwflags=5`），表修好了，看到“暖橙”；
- **他们从未在“表正确”的条件下跑过 `0x07`**。因此 README 的“LUT 颜色 ✅ 修正表真机验证”**只验证了色度**；Y 通道、`0x07`、以及完整的胶片 look 都还没验。
- 他们自己的文档也自相矛盾：`GX9-交接文档-当前状态.md:362` 与 `analysis-route-review` 都写“flags 用 0x07（0x05 只出色度）”，但最终卡用 0x05。**这不是“未定论”，是他们没做 A/B 就换了配方。**

**结论**：**我们站得住，他们这条错了/至少没验完。** 下一步必须让他们用 `0x07` + 修正表重飞一次（最好同一场景，`PANA4263` 对照）。我们 navv13 继续用 `0x07`，不动摇。

### 5.3 `why=0x16`：**两边都没证；但守卫是我们的代码，洞在我们这边**

- 我们 13:55Z 的解释：`0x16 = WHY_PIX`，**在回放模式插卡**时前缓冲是照片不是取景帧 ⇒ 正常拒绝，改到取景态插卡即可。
- 他们现在的解释（`GX9-交接文档-当前状态.md:30`）：“前缓冲像素守卫，**通常是插卡过早/屏幕全黑**”；README §2.2.3 又写“**优先 playback 插卡**”（与我们的建议相反）。
- 事实：F2B3（`cfg=23`）、F2B3b（`cfg=25`）、LUT-FIX（`cfg=25`）**三次都是 `why=0x16`**；他们的 2B3b 卡说明写的是“回到 P/取景（不要回放）→ 插卡”，最终日志仍是 `0x16`（是否严格照做，日志无法证明）。

**真正的问题**：`0x16` 来自**我们自己的** `front_looks_like_pixels()`（`port/gx9/navv4/navanav.c:447`）——2048 点采样，全 0 / 全 1 / alpha 合格率 <90% / 全同值 ⇒ REFUSE。它只在 settle 后**采样一次**；`SETTLE` 只是延时，`waited` 是等 scan-out 记录，不是等“像素就绪”。日志里没有 `zero/ones/alpha_ok/uniform` 四个计数，所以我们连是哪一条触发的都不知道。

**结论**：我们的“回放模式”解释**没有被任何日志证实**；他们的“插卡过早”也只是猜测。两边都没修好。**这是我们载荷的可用性 bug，不是他们的**。下一步应改成“重试 + 打印四计数”，而不是继续猜插卡姿势（见 §6.1）。

### 5.4 其它口径差异（不影响结论）

| 项 | 我们 | 他们 | 判定 |
|---|---|---|---|
| CFG 读上限 | 我们 navv5 是 `cfgbuf[512]` / `p_file_read(...,511)` | 他们 f2b 是 `cfgbuf[1024]` / 1023 | 各自 payload 的事实，不冲突；“CFG 要短”同结论 |
| `+0x205C` | 我们 13:28 说它是 builder 另写的 0xA8 块 | 他们/Muyky 更正：`+0x205C = +0x14E4+0xB78`，签名后附属块 | 已一致；`r0+0x14E4` 为准 |
| `0x05` 的语义 | 我们 13:55 说“只出色度” | 他们 08:19 文档也写“0x05 只出色度” | 我们与他们的**文档**一致，是他们的**最终卡**不一致 |

---

## 6. 我们下一步怎么应对

### 6.1 LUT 计划：骨架不改，改四处

`port/gx9/navv13/` 已经建好（236,668 B，2026-12-09 22:5x 本地 = 14:5xZ），方向与他们的真机结论**一致**：单点 `0x0403F31E`、`0x07`、预打包、serial 签名、`mode=7`。**不要因为他们的 `0x05` 成功就改成 0x05。** 要改的是：

1. **`why=0x16` 守卫加“重试 + 诊断”**（最高优先级，直接卡住上机）
   - `front_looks_like_pixels()` 失败后不要立刻 REFUSE：每 200 ms 重试，最多 15 s；仍失败才 REFUSE。
   - 日志加 `gzero/gones/galpha/guniform` 四个计数（或至少 `alpha_ok` 与 `uniform`），下一次飞行就能定位。
   - 可选 `FORCE=1` 跳过守卫（台架测试用；默认 0，且日志标 `forced=1`）。
   - 这不是“为了让对方好用”，**我们自己的 navv13 上机也会撞同一个门**。
2. **给 `flags` 加 A/B 开关**（低成本、一次飞行定案）
   - `LUTFLAGS=5|7`（默认 7）。用同一张修正表、同一场景，0x05/0x07 各拍一张；0x05 应“只变色度、黑位不动”，0x07 应“抬黑/对比进画面”。
   - 这同时验证 Y 轴/节点序——0x05 下 Y 不过表，727/729 的 Y 部分其实没被测过。
3. **常驻/生命周期照他们的教训设计**
   - 固件每次 apply 前重置 mode ⇒ 钩子必须常驻；`LUTKEEP` 语义要写清“测试模式、拔电池 10 s 恢复”。
   - 换表必须换 serial；卡包 README 写明“换 NOVALUT.BIN 先拔电池或改 serial”。
   - CFG 保持短（<500 B，无长注释、LF 结尾）。
4. **证据纪律**：每次 LUT 飞行必须同时留 `when=install` 与 `when=final` 两段日志、同一场景的 LUT-on/off 两张 JPEG、以及 `apu0/apu1`；不要再用“同一张照片看起来暖”当唯一证据。

**不建议改的**：钩点（单 BL `0x0403F31E`）、packer（NOVA 逐字节）、`r0+0x14E4`、`mode=7`、`0x07`。这些已被今天的三方证据锁死。

### 6.2 `navv13` 必须马上修的（在发布/回帖之前）

1. **删掉/改写 `test_lut3d_pack.py` 的 `third_party_pack()` 断言**。它把“源表按轴主序走一遍”当成“第三方的打包器”，再和我们的 8 子格打包比，必然 727/729。**这是稻草人**；真正的跨 packer 对比是“同一张 2187 B 源表 → 两家 packer → 比 2916 B 输出”。README §2 的“第三方轴主序 727/729 不同”整段要改写或删除。
2. **改写 README §1 的 flags 表述**。现在写“GX80 实测 + 第三方 GX9 路线都说 0x07 才是完整 LUT（0x05 只出色度）”——但“第三方 GX9 路线”Muyky 用的是 **0x05**（他 14:55Z 才做了 0x07 A/B）；FuchaZ 最终卡也是 0x05。准确说法应是：**GX80 硬件结果（NOVA feat.c）+ 我们的反汇编 + Muyky 14:55Z GX9 A/B** 三条证据支持 0x07；第三方此前的 0x05 是未做 Y 测试的旧配方。
3. **不要把“727/729”写进对外材料**。我们已经在 issue #1 上说过一次，必须撤回（见 §6.3）。

### 6.3 要不要再给他们留言：**要，而且优先级明确**

> **先更正现状**：15:04:33Z 我们已经在 issue #1 发过一条（第 10 条评论）——`ui_wake` 块的 `0xE8003` 应为 **`0xE8004`**（`0xE8003` 是分派比较常量），并附了页 0 item `0x7C` 派生字段（`eep+0x88` bit9）、item `0x07`（`eep+0x6A`）、item `0x36`（`eep+0x84` bit19）、item `0x1A` 单调闸门与 `0x0613B717=0x2B` 单字节写。所以下面 P2 的“给不给三行根因”已经是**已发生**，不再是选项；还剩 P0 两条没发。

| 优先级 | 内容 | 为什么现在发 |
|---|---|---|
| **P0** | **撤回 727/729**：说明我们比的是“打包后 vs 打包前”，他们的 `cube2novaluts.py` 源序与 NOVA `cube.c` 一致，writer 的 8 组打包正确，**不需要任何修改**；附 `verify_nodeorder.py` 的复现 | 我们已经在公开 issue 上说了重话，不撤回会误导他们（和 Muyky）去改一个不存在的 bug |
| **P0** | **`flags` 必须回 0x07 重飞**：给三条证据（我们的反汇编、NOVA `feat.c:918`、Muyky 14:55Z 的 GX9 A/B）；指出 `PANA4263` 的 `apwflags=5` 只验证了 Cb/Cr，黑位/对比未过表；建议同一场景 0x05/0x07 各一张 | 这是他们今天“LUT 颜色闭环”结论里的实质缺口；不纠正，navv11 会带着半条 LUT 上机 |
| **P1** | **`why=0x16` 是我们的守卫**：给出 `front_looks_like_pixels()` 的四个拒绝条件、`SETTLE` 不是重试、`waited` 是 scan-out 记录；告诉他们我们会在下一版加“重试 + 四计数”，并把 `FORCE=1` 的测试卡给他们 | 他们三次 REFUSE，已经在这上面耗了一天；这是我们的锅，应该主动说明 |
| **P2** | **navv11 名字撞车**：我们的 navv11 = navv10 + 页 9（229,840 B `08d1b7c0`）；他们的 navv11 = navv10 + LUT。建议他们改名 `navv10-lut` / `navv14-lut`，或明确只在他们的 worktree 用 | 两边都在公开仓库说“navv11”，迟早对不上 |
| **P2** | **L2 分派器 6 个坑**（如果他们以后走直调）：行表必须是该页的、level=2、未实现 case 静默成功、返回值无意义、level 0 不读值、闸门查 `state==4` | 他们现在走 `p_ui_call`，不急；但 navv10/navv11 合并时会用到 |
| **P2（已发生）** | **页 0 四行根因已在 15:04Z 发给他们**：item `0x07`→`eep+0x6A`、item `0x36`→`eep+0x84` bit19、item `0x1A` 单调闸门（`0x0613B717=0x2B` 单字节）、item `0x7C`→`eep+0x88` bit9 | 已发；省他们 navv10 三飞，但也把我们 A 级根因资产交出去了——**差异化窗口按天计**，后续要靠“谁先飞通”而不是“谁先解释” |

**不要发**：任何“你们的 LUT 没生效/颜色不对”的泛泛判断；他们的 apply 路径是对的，问题只在 flags 与表。也不要再提“节点顺序”作为风险。

### 6.4 借 / 避清单（今天新增）

**借**：

| # | 借什么 | 出处 | 怎么用 |
|---|---|---|---|
| 1 | `apwrite/apcalls/apwflags/apsel/apu0/apu1` 这组日志字段 | F2B–LUT-FIX 日志 | 我们 navv13 的 LUT 飞行日志照抄；尤其 `apu0/apu1` 能区分 live/still |
| 2 | 短 CFG（280 B / 25 key）+ 无注释 | `LUT-FIX-cef15d2a.NOVAHOLD.CFG` | 我们的卡包 CFG 也照此写；注释放 README，不进 CFG |
| 3 | “先拔电池 10 s → 取景 → 插卡 → 拍 JPEG → 拔电池 → 拷到电脑看文件”的测试流水 | 2B3b 卡说明 | 我们 navv13 的 LUT 验收同样需要“看文件本身”，不能只看回放 |
| 4 | 触摸签名的“稳定部分”设计（entry + 邻字 + 窗口扫 `0x0102EBA9`） | `0006` patch | 我们的 `fwid` 式自校验也不要绑定 BL 半字 |
| 5 | `LUTKEEP` + `LUTSEL` 的强制选表 | F2B2 | 测试时绕开菜单 store 的 `apsel=1` 问题 |
| 6 | Muyky 的 OSD/按键四条（uncached 别名：地址或上 `0x10000000`、`0xRRGGBBAA`、离屏合成、watchdog） | 14:55Z 评论 | 若做 HUD/菜单叠层直接用；与我们的 OSD 结论一致 |

**避**：

| # | 避什么 | 原因 |
|---|---|---|
| 1 | 钩 `0x8405056C` / `0x841BAFC0` 函数入口 | 关机/死机（3a/3b）；builder 不跑 |
| 2 | 写 kind=1 槽 / 硬编码 slot 号 | 全是垃圾；live section 会换 slot |
| 3 | 固定签名不换 | 换表不重传；必须 serial |
| 4 | 一次性写 section | 固件每次 apply 重置 mode |
| 5 | 长注释 CFG | 1023 B 截断（我们 511 B 更危险） |
| 6 | 用 `0x05` 当完整 LUT | 只出色度；Y 不过表 |
| 7 | 把“打包后输出”和“打包前源序”对比 | 我们自己的 727/729 错误；navv13 里还埋着 |
| 8 | 只跑恒等/暖冷中性回归 | 抓不到轴/子格错；要非对称色度 + Y 反相 |

---

## 7. 方法与限制

- **commit 列表**：`GET /repos/FuchaZ/gx9-firmware-lab/commits?since=2026-12-09T00:00:00Z&until=2026-12-10T00:00:00Z&per_page=100` → **27 条**，HEAD `1efef2fa`；14:28Z 之后再查一次 → **0 条**（截至 15:05Z）。
- **代码/文档读取**：`git clone` 全量 1.7 MB（`out/fuchaz-latest/repo`），避免 27 次 commit API 的 60/h 限速；共读 11 份 `out/hwlogs/20261209/*.LOG` + 5 份 `.CFG`、7 份分析文档、README/PROGRESS/交接文档、`port/gx9_lut.h`、`tools/cube2novaluts.py`、`patches/gx9-nova-menu/0006/0008`。
- **issue 线程**：`GET /issues/1/comments` 三次 → 截至 15:04:33Z 共 **10 条**（FuchaZ 1 / Muyky 2 / angelevil-code 7）。最后一条是我方 15:04Z 的 `ui_wake` 字节更正 + `0x7C`/三行根因；本报告写稿前已读。
- **API 用量**：core 约 5 次（repo meta 1、commits 2、comments 2；clone 不计 API）；远低于未认证 60/h。
- **未获取/未证**：
  1. FuchaZ 的 f2b 分支源码（`nav_lut_img.c`/`nav_lut_apply`）不在公开仓库，只有 patch 0008 的调用点；我们据“8 组”文档 + 真机结果推断其打包正确，**未逐行读**。
  2. `LUT-FIX` 只有 `when=install`（+57 ms）日志，**没有 `when=final`**；`apu1=0` 不能证明 still 路径。
  3. `why=0x16` 的四个守卫计数没有打印，**无法判定**是“全 0 / 全 1 / alpha / uniform”哪一条。
  4. `PANA4263` 是 1280×960 的小图；没有同场景 LUT-off 对照，因此“暖橙=完整 LUT”只能算**色度**证据，不能算 Y 证据（与 §5.2 一致）。
  5. 11 个日志的 `when=install/final` 时间戳未逐一提取；本报告按文件名/字段归类，未做时间轴复算。

---

## 附录 A · 证据索引（可复跑）

**仓库缓存（工作区）**：`out/fuchaz-latest/repo/`（`1efef2f`）
**commit 原始 JSON（工作区）**：`out/fuchaz-latest/commits.json`、`commits_late.json`
**issue 线程（工作区）**：`out/fuchaz-latest/comments.json`、`comments2.json`、`comments.txt`、`last_comment.txt`
**复算脚本（工作区）**：`out/fuchaz-latest/verify_nodeorder.py`（本报告 §5.1 的 727/729 复现）

**今天 11 份日志 + 5 份 CFG（真机）**：
`NAVV5-12pages-SW0` · `NAVV5-12pages-SW3` · `NAVV5-trim-SW3-kw3` · `pre-lut` · `LUTWRITE2-086a1c62` · `FLIGHT0-5ec62ebd` · `FLIGHT2A-3349ca0a` · `FLIGHT2B-80352f11` · `FLIGHT2B2-76bc4bfe` · `F2B3-REFUSE-9f20d762` · `LUT-FIX-cef15d2a`
**照片**：`PANA4258-evidence.jpg`（蓝）· `PANA4260-evidence.jpg`（原色）· `PANA4263-LUT-FIX-evidence.jpg`（暖橙）

**今天读的关键文档（FuchaZ 仓库内）**：
`README.md` §2 · `PROGRESS.md` §1.12–§1.22/§2.4–§2.7/§4 · `GX9-交接文档-当前状态.md` · `out/analysis-lut-cbcr-swap-2026-12-09.md` · `out/analysis-navv10-integration-2026-12-09.md` · `out/analysis-muyky-gx9-film-test-2026-12-09.md` · `out/analysis-route-review-2026-12-09.md` · `out/analysis-gx9-ui-task-p_ui_call-2026-12-09.md` · `GX9-地址表-v0.md` §8.1b · `patches/gx9-nova-menu/README.md` + `0006/0008`

**上游对照（工作区 `repo/`，即 frxncyyy/nova）**：
`repo/developer/src/lut3d.c`（`grp_order`/`lut3d_pack`）· `repo/developer/src/cube.c:87`（`node_rgb` 索引）· `repo/developer/src/feat.c:918`（`lut_flags=7` 原注释）· `repo/developer/src/lut3d.h:38-42`（bit1 语义未证）· `repo/developer/DEVELOPERS.md §5.5`

## 附录 B · 一句话给主线程

**今天他们真机闭环的是“色度正确的 LUT”，不是完整 LUT（`apwflags=5` 丢 Y）；727/729 是我们自己比错了阶段，必须撤回；`why=0x16` 是我们守卫的一次性采样，不怪他们；navv11 只是计划，且名字和我们的页 9 版撞车。** 我们下一步：navv13 骨架不动，先修守卫重试 + 修掉 navv13 里的 727/729 稻草人，再用 0x07 飞一次同场景 A/B——这一次我们有机会比他们先拿到“完整 LUT”的真机证据。
