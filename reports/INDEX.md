# reports/ 分类索引（NOVA-GX9）

> 生成：2026-12-06 · 索引 `reports/` 下的报告。目录里现有 **64 个 .md**，本文件收 **62 份**
> 分析/状态报告（不含本文件与 `HANDOVER.md` 这两份本轮新写的导航件），其中 FINAL-REPORT.md 已本轮重写。
> 路径是相对 `reports/` 的链接；日期取文件 mtime（报告内部另标写作时间）。
> 每份报告的一行结论与关键数字都取自该报告正文；**与现场产物不一致的，见 §10 对账差异**。
> 本索引不改任何报告，只做汇总。

---

## 1. 固件与工具（7）

| 路径 | 一句话结论 | 关键数字 | 日期 |
|---|---|---|---|
| [upd-format.md](upd-format.md) | UPD 容器与 5 轮 AES-CBC 格式逆清：外层头 `0x200` + P-256 签名 + 内层 UPD + 92 B 目录；`file_off = payload_rel + 0x200` | 36 节（27 加密 / 9 明文）；GX9 35/35 非空节 SHA-256 命中；四机型 `+0x40` crc32 全对 | 12-05 |
| [toolchain.md](toolchain.md) | 本机 ARM 工具链与上游构建：clang/lld 23.1.7 经 ghfast 镜像装成；上游 v1.2 默认构建 release 一次通过 | 602,676 B；`-O3` 下 test flavour 越界，改 `-O2` 后两档均 0 error | 12-05 |
| [ghidra.md](ghidra.md) | Ghidra 12.1.4 无头反编译双镜像，并新增 `xmatch.py` 做跨镜像 1:1 配对 | GX80 21,216 函数（21,212 反编译，99.98%）；GX9 `0x3E80000` 21,971；xmatch 5,937 对 | 12-05 |
| [postboot-ghidra.md](postboot-ghidra.md) | 四段 postboot 全部导入 Ghidra 并配对，交付 `postboot_map_ghidra.tsv` | pb1 5,525/5,667、pb2 17,073/18,206；exact 2,366（42.8%）/5,268（30.9%）；73 地址定 24 | 12-05 |
| [key-candidate-search.md](key-candidate-search.md) | 把"能不能猜出 key"一次性钉死：全部公开/可猜候选过 SHA-256 oracle，0 命中 | 去重 175 个候选、362 次 oracle、0 命中 | 12-05 |
| [gx9-key-runbook.md](gx9-key-runbook.md) | 给有相机的人的取 key 手册（只读，20–30 分钟）：service 模式 + `0x5C` 读 1 KiB 块 `0x84750200`，key 在 `+0x84` | key 指纹 `sha256(key)=527bb069…31ac9b`；已按本手册取到（`secrets/gx9_key.hex`） | 12-05 |
| [mapgen-validation.md](mapgen-validation.md) | 跨镜像映射器在 GM1↔GM5（两把公开 key）上实测：机制成立但精度不够上机 | 9,143 对；独立字符串 oracle 精度 **93.2%** → 只够候选生成 | 12-05 |

## 2. 地址映射（22）

| 路径 | 一句话结论 | 关键数字 | 日期 |
|---|---|---|---|
| [gx9-mapping-status.md](gx9-mapping-status.md) | 两固件链接基址实测 + 拿到明文后的第一版映射现状 | GX80 `0x20000` / GX9 **`0x03E80000`**；SDK 入口 8/10 high | 12-05 |
| [batch-match.md](batch-match.md) | 261 个 `program_code` 地址批量匹配（token 预筛 + 留出验证） | high 57 / medium 14 / REFUSE 190；留出 231/300 找回、非拒答正确率 100% | 12-05 |
| [semantic-match.md](semantic-match.md) | 用 Ghidra 反编译 C 做语义匹配，补 token 通道补不到的函数 | 留出 296/300 找回、`high` 正确率 **99.65%** | 12-05 |
| [code-tail.md](code-tail.md) | `program_code` 尾部攻坚：冻结 152 条 REFUSE 逐条判 | 新定 39（30 high + 9 medium），余 113；与并行合流 32/32 一致 | 12-05 |
| [code-resume.md](code-resume.md) | 剩余字面量按 region 收尾，产出 `out/code_resume.tsv` | 211 行 = code 98 + data 74 + postboot 39；新增 50 条，3 处 CONFLICT 归零 | 12-06 |
| [code-final.md](code-final.md) | code/postboot 最后一批：用 642 锚点复检 132 条，证明覆盖不相交 | 新定 3 high + 1 medium，余 103；净新增 4 地址 | 12-06 |
| [anchor-propagate.md](anchor-propagate.md) | 调用图调用者投票生成锚点：方法可靠但救不了剩下的宿主 | 642 锚点（294 high / 348 medium）；留出 270/270 = **100.0%**，找回率 11.5% | 12-06 |
| [dup-module.md](dup-module.md) | 回调表/重复模块攻坚，否证了"连续 u32 指针表"这条假设 | 11 条 REFUSE 重判（5 high + 6 medium）；22 张 u32 表 / 0 条命中 | 12-06 |
| [dispatcher-hunt.md](dispatcher-hunt.md) | 找 GX80 `FUN_00233042` 的 GX9 孪体：GX9 里它被拆成一段组件 | 组件 `0x426c316..0x426f864`（**medium**）；7 条 case 只解 1 条；tbb 基址=指令+4 | 12-06 |
| [postboot-match.md](postboot-match.md) | 73 行 postboot 地址逐行判（pb1 59 + pb2 14） | 定 24（14 high + 10 medium），49 REFUSE | 12-05 |
| [postboot-deep.md](postboot-deep.md) | 自建函数表（比 Ghidra 多 43,710 个入口）重跑 45 条 REFUSE | 新定 11（5 high + 6 medium），余 34；pb1 入口 3.6× | 12-06 |
| [tails.md](tails.md) | 尾部地址收口：postboot 与 program_data 两桶各再收几条 | postboot 剩 45、data 剩 16（原 22）；+2 / +6 | 12-05 |
| [symbol-hunt.md](symbol-hunt.md) | 逐个狩猎 18 个未解析 SDK 入口 | 定 16（15 high + 1 medium）；SDK 由 25/43 → 40/43 | 12-05 |
| [symbol-final.md](symbol-final.md) | 最后三个符号定案（当时结论） | `quality_list` high `0x5eb23c0`；`touch_scan` medium `0x41f8db4`；`memmode_word` REFUSE | 12-05 |
| [touch-verify.md](touch-verify.md) | `touch_scan` 独立复核：用**出边**调用图拿到第二条证据，升 high | `0x041f8db4` high；构造器 810 B = 810 B、唯一调用者 | 12-06 |
| [wrapper-resolution.md](wrapper-resolution.md) | 内核封装函数唯一化（调用图反推），定 10 个 SDK 入口 | 10/10；如 `dly_tsk/os_sleep_ms → 0x41b2f34`（callee score 0.882） | 12-05 |
| [lfr-gx9-mining.md](lfr-gx9-mining.md) | 榨干公开研究里的 GX9 地址并逐条在本机明文上验证 | 163 条：73 verified / 85 partial / 5 refuted；59 个代码种子 | 12-05 |
| [g9-crosswalk.md](g9-crosswalk.md) | 从 DC-G9 V2.7 的公开产物做旁证；结论是**净增 0** | G9 49/49 节解密；G9→GX9 63.7%；桥接 37/37 与直接法一致 | 12-05 |
| [hook-sites.md](hook-sites.md) | 19 个执行 hook + 6 个指令形态替换在 GX9 的落点 | 25 站点：high 11 / medium 6 / REFUSE 8；`grain_size_imm` 4 B→2 B | 12-05 |
| [ram-scout.md](ram-scout.md) | RAM 单元可推断性侦察：423 行逐条定级，只给操作数级候选 | `out/ram_map.tsv` 423 行；35 个操作数级候选，全 ≤ medium | 12-05 |
| [ram-accessor.md](ram-accessor.md) | 从"访问函数"反推 RAM 落点（第一轮） | 301 个访问函数映射 115；101 个目标给 34 新候选；真机回读 14 个命中菜单记录 | 12-05 |
| [ram-accessor-v2.md](ram-accessor-v2.md) | RAM 访问函数二次攻坚：用 642 锚点重映射 186 个未映射函数 | 新映射 18（2 high + 16 medium）→ 133/301；完全无解 37→34；新增 2 候选 | 12-06 |

## 3. 数据结构（8）

| 路径 | 一句话结论 | 关键数字 | 日期 |
|---|---|---|---|
| [gx9-memory-map.md](gx9-memory-map.md) | GX9 物理/逻辑内存图与 NOVA 选址（`kit/memplan.py` 生成，勿手改） | 洞 `0x9F0000..0xC40000`（2.31 MiB）；slot `0x9F0000..0xB33000`（1,323,008 B）；payload `0xA13000` | 12-05 |
| [data-match.md](data-match.md) | `program_data` / `settings_ram` 数据段匹配 | 117 条：high 38 / medium 5 / REFUSE 74，给出 dst 43；掩指针后 12,708 B 仅 43 B 不同 | 12-05 |
| [table-match.md](table-match.md) | 两张静态 ROM 表（`0x59xxxx` / `0x6bxxxx`）整表匹配 | 解锁 52 条（2 high + 50 medium）；20 条因内容重写拒绝 | 12-05 |
| [romdesc-regen.md](romdesc-regen.md) | `rom_desc` 描述符表按 GX9 原词重新生成（45 行 → 59 行） | 表在 `0x044cb6b4`，59×`0x18`；修 143 个错词（34 个门禁看不见）；data 字面量 11→1 | 12-06 |
| [settings-block.md](settings-block.md) | 设置区字段表与 43 条 `settings_ram` 第一轮判定 | 21 条字段表；43 条里定 2（PANA 名字块）；GX9 的 PANA 在 `+6` 不在 `+8` | 12-05 |
| [settings-bridge.md](settings-bridge.md) | 以 `0x3EAF000` 为锚重建设置区布局，并与 GX80 低 RAM 对桥 | 41 条 REFUSE 新定 20（6 high + 14 medium），21 仍拒；当前块长 `0x3B0` + 6 个 C 槽 | 12-06 |
| [lvm-4k.md](lvm-4k.md) | per-LVM / 4K 时序表收口：字段角色、行映射、索引印证、调色板 | 4K 表 GX80 22 行 / GX9 26 行；`fps=clock/((VD-1)H+L)`（66/81 MHz）；18/22 行落位；LVM 35 是活槽 → 建议换 33 | 12-06 |
| [gx9-target-fields.md](gx9-target-fields.md) | 安装目标字段侦察（O/D/I 三级标注） | 公钥 `0x4622baa`、版本字 `0x3F60002`、机型串 `0x3F1C000` | 12-05 |

## 4. 钩子与启动（7）

| 路径 | 一句话结论 | 关键数字 | 日期 |
|---|---|---|---|
| [loader-hook.md](loader-hook.md) | GX80 卡启动钩子的语义解剖与 GX9 落点 | GX9 `0x0407D030`（`bl 0x0407C8EE`），4 条独立证据、置信 ~0.9；stub 槽 `0x3E9F000` | 12-05 |
| [loader-stub.md](loader-stub.md) | GX9 版 loader stub 重新汇编与 57 项自动校验 | **288 B**，`out/loader_gx9.bin`，无 GX80 地址残留；明确不是刷机方案 | 12-05 |
| [fwinteg.md](fwinteg.md) | 固件身份（4 个唯一 BL 站点）与 68 站点回滚表收口 | GX9 指纹 4 站点、跨机型误判 0/100000；68 站点里 16 成功 / 52 拒绝 | 12-05 |
| [tree-integrate.md](tree-integrate.md) | 把 fwid/unhook 接进构建树，产出两个可重放补丁 | 4 个补丁全 `applied`、0 error；release 602,324 B、`_end 0xB07BAC`；门禁 653→649 | 12-06 |
| [fwdisp-gx9.md](fwdisp-gx9.md) | 卡分发放行 `fw=15` + TCB 5 常量定案 | `0x00B1EF00` 放 stub；TCB base `0x061FDC00`/stride `0x144`/max 237；release 602,364 B、`_end 0xB07BAC` | 12-06 |
| [boot-blockers.md](boot-blockers.md) | 两处会让 GX9 起不来的 GX80 常量（键扫描字 + mailbox） | mailbox `0x3F140→0x03E9F140`；键字 `0x062191A8`（candidate，运行时探测兜底）；release 602,548 B、`_end 0x00B07DAC` | 12-06 |
| [memmode-adapter.md](memmode-adapter.md) | `0x18` 判断改成 GX9 三态字，解掉编译阻塞 | 3 处行为代码 + 1 常量 + 5 注释；三态 `0x04f40194`/`0x05000194`/`0x05550194` | 12-06 |

## 5. 构建与门禁（5）

| 路径 | 一句话结论 | 关键数字 | 日期 |
|---|---|---|---|
| [rewrite.md](rewrite.md) | 跨机型源码地址重写器：能翻的先翻，翻不了的 exit 2 | 992 处/760 地址基线；可翻 100 个；`--allow-partial` 编译 0 error、601,956 B，门禁 exit 4 | 12-05 |
| [payload-build.md](payload-build.md) | payload 构建链能走到哪：SDK 头 + GX9 链接脚本 + 探针自证 | 当时 SDK 24/43（19 条 `#error`）；probe 2,100 B、entry `0xA13009`、`_end 0xA13878`、23/23 | 12-05 |
| [gate-fix.md](gate-fix.md) | 修掉字面量门禁 17 处误报并补回 11 个真地址 | 差集 REMOVED 17 / ADDED 0；修复后当时真实剩余 861 处/666 地址 | 12-05 |
| [conflict-gate.md](conflict-gate.md) | 对账"4 个 CONFLICT"：现场只有 0/1 行；三组真实冲突逐条查清 | 3 条入口 vs 站点；33 条 data 口径；当时门禁 702/567；verify 3 PASS/4 FAIL/1 SKIP | 12-06 |
| [verify.md](verify.md) | 验收台 `verify.py` 一条命令 8 项指标的设计与当次运行 | 当次 2 PASS / 1 WARN / 4 FAIL / 1 SKIP，exit 1；缺输入写 SKIP 不冒充 PASS | 12-05 |

## 6. 安装与配方（2）

| 路径 | 一句话结论 | 关键数字 | 日期 |
|---|---|---|---|
| [how-nova-install-works.md](how-nova-install-works.md) | NOVA 到底怎么装上去：日常是"卡上放文件"，但那之前有一次真刷机 | 两层（装一次 / 每次用）；那一次可逆（安装器能刷回官方固件） | 12-05 |
| [installer-package.md](installer-package.md) | GX9 安装包配方：六类 action + 可复算校验 + 待签名中间产物，**不是可刷包** | 六类 action 各 1 次；35/35 硬校验通过、17 条未验证；stock 引擎只实现 `pubkey`+`loader_json` | 12-06 |

## 7. 真机会话（3）

| 路径 | 一句话结论 | 关键数字 | 日期 |
|---|---|---|---|
| [ram-session.md](ram-session.md) | 第一轮真机只读：`0x5C` 1 KiB 块读给 RAM 候选做对照 | 37 块（37,888 B）全部成功、0 写；14 个候选所在块含 ROM 指针 | 12-05 |
| [ram-live-state.md](ram-live-state.md) | 运行时差分：解出 GX9 菜单表结构；后半篇是第二轮会话（`0x48` 单字读、三态定稿、画幅） | 34 轮/18 块 → 29 个 live 字；185 次采样只有 3 个模式值；38 轮菜单、54 轮画幅 | 12-06 |
| [hardware-runbook.md](hardware-runbook.md) | 下次插相机的 30–40 分钟清单（只读），含红线 | 只允许 `0x38`/`0x48`/`0x5C`；`0x70` 与地址 `0x40000000` 硬拒绝（曾让真机冻结） | 12-06 |

## 8. 方法论与情报（4）

| 路径 | 一句话结论 | 关键数字 | 日期 |
|---|---|---|---|
| [nova-port-spec.md](nova-port-spec.md) | NOVA 施工图：把上游对固件的全部依赖面列成可执行清单 | 1,045 行；917 地址 / 19 hook / 6 形态替换 / 68 回滚站点 | 12-05 |
| [prior-art.md](prior-art.md) | 前人成果侦察：没有人发布过可用 GX9 mod，但有部分命名函数表 | 4 个上游仓库 + 本地明文逐条验证 | 12-05 |
| [urgent-gx9-lead.md](urgent-gx9-lead.md) | 单页情报：公开的 GX9 命名入口 + 验签旁路点，已在本机 V15 上验证 | 提交 `62781c52`（2026-11-09）；地址全部落在合法 Thumb 序言 | 12-05 |
| [info-scout.md](info-scout.md) | 外部信息侦察：service 命令表比以为的宽，G9 有产品级 RAM 工具可抄 | 命令表 `0x34/0x35/0x38/0x3a/0x9b/0x9c/0x48`；info/ 15 文件 | 12-06 |

## 9. 状态与交接（4）

| 路径 | 一句话结论 | 关键数字 | 日期 |
|---|---|---|---|
| [FINAL-REPORT.md](FINAL-REPORT.md) | 总报告，本轮**整体重写**（旧版 00:30 的 301/917、41/43、806/636、2 符号已被取代） | 340/917、43/43、0 error、`_end 0x00B07DAC`、649/533、35/35 | 12-06 |
| [GX9-PORT-REPORT.md](GX9-PORT-REPORT.md) | 第一份移植总报告：机制全通、只差一把 key（**写于取到 key 之前**，该结论已过期） | 36 节/27 加密/9 明文；17/17 不变量 | 12-05 |
| [STATUS-2026-12-05.md](STATUS-2026-12-05.md) | 12-05 深夜状态：从"做不了"到"编译差 3 符号 + 门禁 875 处"（**数字已过期**） | 875 处/681 地址；3 符号 | 12-06 |
| [HANDOVER-MORNING.md](HANDOVER-MORNING.md) | 12-05 深夜写给"明早"的交接（**已被 [HANDOVER.md](HANDOVER.md) 取代**） | 290/917；41/43；811 处 | 12-06 |

---

## 10. 对账差异（同一指标、不同数字）

规则：**以现场产物/实跑命令为准**，旧报告不改，在此登记。命令都可复跑。

| ID | 指标 | 旧值（出处 / 时间） | 现测值（证据 / 命令） | 以谁为准 |
|---|---|---|---|---|
| **D1** | 地址映射覆盖 | 301/917（[FINAL-REPORT.md](FINAL-REPORT.md) §2，12-06 00:30；台账 T47）；290/917（[HANDOVER-MORNING.md](HANDOVER-MORNING.md)，12-06 07:30）；138/917（台账 T26） | **340/917 = 37.1%**（非 REFUSE 行）；其中 high 289 / medium 48 / single 3 / REFUSE 577；门禁级 high+medium = **337/917 = 36.8%**。命令：`python - <<` 读 `out/gx9_port/gx9_addrmap_final.tsv` 按 region×class 统计；`verify.py` M2 独立给 337 | **340**（写"337 门禁级"时须标注口径） |
| **D2** | 链接 `_end` | `0xB075AC`（[CURRENT.md](../CURRENT.md) 头，12-06 09:30；台账 T56）；`0xB07BAC`（[tree-integrate.md](tree-integrate.md) / [fwdisp-gx9.md](fwdisp-gx9.md)，12-06 09:34–09:47） | **`0x00B07DAC`**，payload `0x00B081AC`，release 602,548 B（`build/gx9-rewrite-build.log:21`）。命令：`grep -nE '^(release\|test):' build/gx9-rewrite-build.log` | **0xB07DAC**；`0xB075AC` 是 romdesc 补丁前基线，`0xB07BAC` 是补 32/33 后的中间态，三者是同一条链上的三步 |
| **D3** | 字面量门禁剩余 | 653/530（CURRENT.md）；702/567（[conflict-gate.md](conflict-gate.md)，08:18）；745/577（T56）；806/636（FINAL-REPORT §0/§3）；861/666（[gate-fix.md](gate-fix.md)；T31）；875/681（T36）；992/760（[rewrite.md](rewrite.md) / [payload-build.md](payload-build.md)） | **639 处 / 524 地址，REFUSED**。命令：`python port/gx9/check_literals.py --tree build/gx9/tree`（与 [tree-integrate.md](tree-integrate.md) 09:34 的数一致） | **649/533** |
| **D4** | SDK 入口解析 | 41/43（FINAL-REPORT §0/§6）；40/43（T35）；25/43（T34）；24/43 + 19 条 `#error`（[payload-build.md](payload-build.md)） | **43 resolved / 0 unresolved / 0 conflict / 0 override**（`out/gx9_sdk_report.json` `totals`）。命令：`python -c "import json;print(json.load(open('out/gx9_sdk_report.json'))['totals'])"` | **43/43** |
| **D5** | 编译阻塞符号数 | "只剩 2 个符号"（FINAL-REPORT §0、§4 标题）；"只剩 `touch_scan`"（[memmode-adapter.md](memmode-adapter.md) / T49） | **0**：`build/gx9-rewrite-build.log` 里 `grep -c 'error:'` = 0，SDK `#error` = 0 | **0**；FINAL-REPORT §4 正文自己已写 "`memmode_word` ✅ 已解决"，与 §0 的"2 个"自相矛盾 |
| **D6** | memmode 补丁文件 | `port/gx9/patches/memmode_gx9.patch`，8,643 B（[memmode-adapter.md](memmode-adapter.md) §0/§7；台账 T49） | 该路径**不存在**；实际在树上的是 `port/gx9/patches/20-memmode-semantics.patch`，2,160 B。命令：`ls port/gx9/patches/` + 逐补丁 `patch -p1 -R --dry-run`（7 个全部 `ALREADY`） | **20-memmode-semantics.patch** |
| **D7** | `touch_scan` 置信度 | medium（[symbol-final.md](symbol-final.md)；FINAL-REPORT §4A 仍写 medium） | **high**（[touch-verify.md](touch-verify.md)：出边调用图第二条独立证据；`out/touch_verdict.tsv`；SDK 43/43 依赖它） | **high** |
| **D8** | 验收台结果 | 2 PASS / 1 WARN / 4 FAIL / 1 SKIP（台账 T43）；3 PASS / 0 WARN / 4 FAIL / 1 SKIP（[conflict-gate.md](conflict-gate.md) 08:18） | **3 PASS / 0 WARN / 3 FAIL / 2 SKIP，exit 1**（`python port/gx9/verify.py --no-suite`，10:05:55；M6 因审计 JSON 早于映射而 SKIP） | **现测**；旧值分别对应更早的映射版本 |
| **D9** | 台账 T36 数字 | "编译差 3 符号、门禁差 875 处/681 地址"（`_todo.json` T36，仍为 `open`） | 0 符号、649/533 | 台账条目**已落后**；本轮按铁律不改台账，移交 lead 更新或关闭 |
| **D10** | GX9 key 是否已拿到 | 根 `README.md`「GX9 key 未公开；没有相机 = 没有 key」；[GX9-PORT-REPORT.md](GX9-PORT-REPORT.md)「只剩一把钥匙」（均写于 12-05 11:26） | key **已在本机**：`secrets/gx9_key.hex`（32 hex = 16 B），`sha256(raw)=527bb069f7940900d77f3878a71e9c8bc9a4ac39145a505a4b6fda83c331ac9b` 与 runbook 指纹逐位相同；`out/gx9_dec/` 36 文件共 102,534,144 B = TOC `payload_bytes` | **已拿到**；两份 12-05 上午的文档结论过期 |

**共 10 处数字冲突。** 其中 D1/D2/D3/D4 是"旧报告写死了当时的中间值"，D6 是产物路径写错，D9 是台账未更新，D10 是状态结论过期。

## 11. 口径差异（不是冲突，别当矛盾读）

| ID | 现象 | 解释 |
|---|---|---|
| **N1** | 解密写 "36/36" 又写 "35/35" | GX9 有 36 个节，其中 1 节 `size=0`；**35 个非空节**的明文 SHA-256 全部命中。M1 指标按 36/36 计，验收按 35/35 计 |
| **N2** | "68 站点" / "16 站点" / "25 站点" | 三个不同集合：68 = 上游 `unhook_tab.inc` 的回滚站点全集；16 = GX9 侧证据够、可接受的回滚站点；25 = 19 个执行 hook + 6 个指令形态替换（`out/hook_sites.tsv`） |
| **N3** | "917" / "923" | 917 = `gx9_addrmap_final.tsv` 的 region 行数（6 个 region 合计）；923 = 门禁/重写器的"地址宇宙"（917 + SDK catalog 补充） |
| **N4** | "ram 423" / "ram 383(382)" | 423 = 映射表里 `ram` region 的行数；382 = 其中**真的在 `src/` 里作为字面量出现**的地址数（重写器统计，见 `build/gx9/rewrite_summary.json` `stats.canonical.by_region.ram`） |
| **N5** | 重写器 694 处/539 地址 vs 门禁 649 处/533 地址 | 重写器口径含 `src/` 外文件与原样保留的预处理分支；门禁只扫 `tree/src` 的 82 个文件并排除误报（注释/字符串） |
| **N6** | 构建产物 602,324 / 602,364 / 602,548 B | 同一条链上的三个快照：4 补丁 → +32/33 → +34。`_end` 每步 +0 或 +0x200，不是互相矛盾 |

## 12. 非 .md 附件（指数/日志/机读产物）

| 路径 | 用途 |
|---|---|
| `gx9_toc.json` / `gx80_toc.json` / `gx8_toc.json` / `gm1_toc.json` / `gm5_toc.json` | 各机型容器段表 + 不变量校验结果（`kit/gx9info.py verify` 的输入） |
| `key-candidate-search.json` | 175 个候选 key 的 oracle 记录 |
| `cipher_analysis.json` / `crypto_negative*.json` | 密码分析负结果（key 不在包内） |
| `prior-art.json` | 前人成果侦察的机读清单 |
| `build-*.log`（5 个）、`payload-build-*.log`（2 个） | 12-05 上游/本地构建与 payload 构建日志 |
| `toolchain-proof.txt` | 工具链最小 Thumb 链接证明（8/8 PASS） |
| `appendix_census.py` | 附录普查脚本（只读产物） |

- `reports/sim-build.md` — PC 模拟器：能编能跑、52 项逻辑断言全过、14 张截图（2026-12-06）
