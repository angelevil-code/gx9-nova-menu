# 台账证据修复报告（`verify` 占位文本 → 真实出处）

> 2026-12-06 · 项目 NOVA-GX9 · 角色：ledger-evidence（subagent）
> 产出：`out/verify-repair.json`（补丁，105 条）、`out/verify_repair_check.py`（复核脚本）、本文件
> **未改**：`_todo.json`、`repo/`、`build/`、`port/`、`CURRENT.md`、任何既有 `reports/*.md` 的**内容**（唯一一次生成器 mtime 副作用见 §6-2）。
> 补丁只做一件事：给每条补 `verify`，不动 `status`、不动 `title`。

---

## 0. 一页纸

| 项 | 数字 | 说明 |
|---|---:|---|
| 扫描时占位条目 | **108 / 138** | 21:14 快照；108 条 `verify` 同一句 150 字占位文本 |
| 生成时仍在占位 | **105** | 期间 lead 并发修复了 T80 / T44 / T105；台账由 138 增至 142 条 |
| 本补丁修复 | **105** | high **91** / medium **12** / none **2** |
| `EVIDENCE-MISSING` | **2** | T26、T34（见 §2，真正需要重新验证的项） |
| 标题与现状不符 | **13** | 见 §3（含已由 lead 修 `verify` 的 T44/T105） |
| 补丁后 `verify` 去重数 | 38 → **142** | 现存 38 个不同 `verify`（105 条共用占位句）；补丁新增 105 条互不相同 → 142 条全部唯一 |
| 路径存在性假阳性 | 108 → 0 | 旧句首路径 `out/ram_literals_final.tsv` 真实存在，故旧检查全判合格 |
| 越界改动 | 0 主动改动；1 次生成器副作用（2 个文件，§6-2） | |

**confidence 口径**：`high` = 被引文件正文含该条断言的关键数字/地址，且就是报告自己的结论；`medium` = 主题被报告覆盖，但标题数字/状态已过期，或断言由产物 + 报告拼接；`none` = 找不到对应证据，写 `EVIDENCE-MISSING`，不编。

---

## 1. 修复前后对照（抽样 15 条，全表在 JSON）

旧值一律是同一句：`out/ram_literals_final.tsv：resolved 7 / candidate 98 / refuse 333；结论=按区域重排…TCB 平移 +0x44FD74C、菜单页0 +0x418FE2C`（150 字）。这句其实是 **T108 自己的结论**，被批量复制到了 107 条无关条目上。

| id | conf | 新 `verify`（≤160 字，路径开头） |
|---|---|---|
| T01 | high | `reports/GX9-PORT-REPORT.md`：官方 V1.5 包 fw/GX9__V15.zip 100,196,752 B → GX9__V15.bin 102,538,240 B，sha256 c08354c9…f5b801（§1） |
| T14 | medium | `reports/gx9-mapping-status.md`：实测 GX80 0x00020000 / GX9 0x03E80000（众数 46/200 + 四个公开地址唯一命中）；标题写的旧基址已被 T19 更正 |
| T24 | high | `reports/lfr-gx9-mining.md` §5.1：LFR native 文件 API（0x0409A0A5/0x03FEF621/0x04098137）与 NOVA fs_*（0x04209A2C…）是两套，无互相调用 |
| T40 | high | `reports/loader-stub.md`：out/loader_gx9.bin 288 B（sha256 aab8795b…），check_loader.py 57/57 全过、无 GX80 地址残留 |
| T49 | medium | `reports/memmode-adapter.md`：0x18 判断改 GX9 三态 0x04f40194/0x05000194/0x05550194；实际补丁 port/gx9/patches/20-memmode-semantics.patch（2,160 B 见 reports/INDEX.md D6） |
| T55 | medium | `reports/FINAL-REPORT.md`：0x3a/0x9b/0x48 只有 0x48 在真机验证过，另两条按 runbook 待验；标题“可用性验证”需降级 |
| T56 | medium | `reports/regression-audit.md`：条 2 记 0 error / NOVA.BIN 602,548 B / _end 0x00B07DAC，并注明 0xB075AC 是 romdesc 前基线；43/43 见 FINAL-REPORT §0 |
| T72 | medium | `reports/fwdisp-gx9.md` §5.6：fwdisp.ld 未放进补丁，仍需从 0x800000 改到载荷基址 0x00A13000 区（2 KiB 头保留）→ 标题“已接入”不符 |
| T85 | medium | `reports/g9-crosswalk.md`：口径“值见 secrets/，报告不写片段”；本轮扫描 reports/ 0 处 key 原文，只留公开指纹 527bb069…31ac9b |
| T101 | high | `out/ram_snap/cand_readback3.txt`：69 行 = 69 个 RAM 候选真机回读（每行 addr = value） |
| T104 | high | `reports/HANDOVER-2026-12-06.md`：§一.4 钩子+直通 stub 写进闪存，读回 21f6e6ff（bl 0x3E9F000）、槽位 dff800f0、版本 0x0153 |
| T106 | high | `reports/HANDOVER-2026-12-06.md`：§一.5 卡上载荷在相机里执行并调固件 API，GX9OK.TXT 写出（卡启动链全通） |
| T107 | medium | `out/GX9LDR_RAMDUMP.BIN`：304 B 专用 dump 载荷；真机产出 out/ramdump/GX9RAM.BIN 442,488 B（16 B 头 + 13×8 + 442,368 B，见 reports/mod-unlock.md §1.1） |
| T26 | **none** | `EVIDENCE-MISSING：未在 reports/ out/ 找到可对应产物；最接近的是 reports/INDEX.md（只复述台账，未覆盖本条断言）` |
| T34 | **none** | `EVIDENCE-MISSING：未在 reports/ out/ 找到可对应产物；最接近的是 reports/gx9-mapping-status.md（有 14/14，但未覆盖 SDK 25/43）` |

---

## 2. `EVIDENCE-MISSING` 清单（2 条，最需要 lead 知道）

| id | 标题 | 找过哪些地方 | 结果 |
|---|---|---|---|
| **T26** | 合并数据段结果后总覆盖 138/917（code 95 + data 43） | `grep -rn "138\|138/917\|code 95\|95 + 43" reports/`；逐一读 `gx9-mapping-status.md`、`data-match.md`、`batch-match.md`、`rewrite.md` 的口径段；统计 `out/gx9_port/gx9_addrmap{,_union,_final}.tsv` 三份快照 | 仅 `reports/INDEX.md` D1 转述"台账 T26"，无报告出处。三份快照非 REFUSE 分别 52 / 77 / 347，**没有 138 这一档**；`data-match` 只给 data 43，`batch-match` 只给 code 57+14，拼不出 code 95 |
| **T34** | 合流口径修正：保留各通道 verdict；SDK 25/43 解析；图谱审计 14/14 一致 | `grep -rn "25/43" reports/ out/`；`grep -rn "14/14"`；读 `gx9_sdk_report.json` `totals`；对照 `payload-build.md`(24/43)、`symbol-hunt.md`(25/43→40/43)、`INDEX.md` D4 | 仅 `INDEX.md` D4 提到"25/43（T34）"，无报告/产物记录该中间态；14/14 有出处（`gx9-mapping-status.md` §1）。**25/43 这一档无法复现** |

> 这两条不建议硬补：T26 需要重放当时的合流脚本或补一份带日期的快照；T34 需要重跑 SDK 合流或删掉 25/43 这个数字。

---

## 3. 标题需修正清单（13 条，只报告、未改标题）

| id | 现标题（截断） | 建议标题 | 依据 |
|---|---|---|---|
| T05 | …（自动匹配 0 命中，需反编译级比对） | 261 个 program_code 等价函数定位（batch 57 high / semantic 22 high，余 REFUSE 190） | `batch-match.md` §1、`semantic-match.md` §0；"0 命中"是开工时状态 |
| T14 | 实测两固件链接基址（GX80 0x20000 / **GX9 0x4000000**） | …（GX9 **0x03E80000**） | `gx9-mapping-status.md` §2；0x4000000 已被 T19 更正 |
| T26 | …总覆盖 **138/917**（code 95 + data 43） | 补出处快照，否则改为"data 段 43 条落点" | `EVIDENCE-MISSING`，见 §2 |
| T34 | …SDK **25/43** 解析；图谱审计 14/14 一致 | 删掉 25/43，或补合流脚本重跑记录 | `EVIDENCE-MISSING`，见 §2 |
| T44 | 明早交接：30 分钟相机流程 + 上机路线选择 | 标注"历史交接，已被 `HANDOVER.md` 取代" | `reports/INDEX.md` §9；lead 已在本轮替换其 verify |
| T47 | 总报告完成：**301/917、41/43、806 字面量、2 符号** | FINAL-REPORT 重写：**340/917、43/43、639/524、0 符号** | `FINAL-REPORT.md` §0/§3；`INDEX.md` D1–D5 |
| T55 | 新读命令**可用性验证**：0x3a / 0x9b / 0x48 | 读命令清单与验证阶梯：**0x48 已真机验证**，0x3a/0x9b 待验 | `FINAL-REPORT.md` 行 183；`proto-adopt.md` §0（0x9B/0x75/0x35 均未真机验证） |
| T56 | …_end **0xB075AC** < slot 0xB33000 | _end **0x00B07DAC**（602,548 B）< slot 0xB33000 | `regression-audit.md` §3；0xB075AC 是 romdesc 前基线 |
| T72 | **fwdisp.ld 已接入 build-tree** | fwdisp.ld 出卡链接几何**待接入**（0x800000 → 0x00A13000） | `fwdisp-gx9.md` §5.6 明写"未放进补丁" |
| T81 | 补丁序列整理：31 合并 unhook 表+守卫、**33 只留 fw.c** | 33 保留 TCB 改动（**fw.c + unhook.h 两个文件**） | `regression-audit.md` §2 补丁清单：`33-tcb-gx9.patch` = `src/fw.c`, `src/unhook.h` |
| T102 | …**program 仅 252 字节不同** | 改引"整包 68 B 差异（签名+CRC）"或补 252 B 的出处 | `mc282-rebuild.md` §3.3 只给 68 B；252 无报告记录 |
| T105 | Step 2b：装真 loader stub…**卡上先不放 GX9LDR.BIN**（status=open） | Step 2b：装真 loader stub（**已真机跑通，见 T106**） | `HANDOVER-2026-12-06.md` §一.4/5（版本 0x0153、GX9OK.TXT）；lead 已替换其 verify |
| T106 | …真 loader 从卡加载 **96 字节**载荷… | 删掉"96 字节"或补实测载荷大小 | `grep -rn "96 字节\|96 B" reports/` 无出处；其余（GX9OK.TXT）有出处 |

**另有 1 条"过程断言不可复核"（不算标题错）**：T85 的"三份报告里的 key 片段已全部脱敏"。当前 `reports/` 确实 0 处 key 原文（本轮用 16 B 精确匹配扫描），但"三份报告"这个历史过程没有任何报告记录。

---

## 4. 方法（怎么做的）

1. **取范围**：读 `_todo.json`（`encoding='utf-8'`），按 `verify.startswith('out/ram_literals_final.tsv')` 取 108 条；确认 31 个不同 `verify`、同一句重复 108 次。
2. **标题提关键词**：从标题抽十六进制地址/字节数/断言数/产物名（如 T40 的 288 B、57 项；T61 的 0x426c316；T104 的 0x3E9F000）。
3. **先定位报告**：`reports/INDEX.md`（62 份报告的一句话结论 + 关键数字）按主题对号；INDEX 没覆盖的 12-06 后段报告按命名对（`loader-stub.md`、`write-route.md`、`policy-route.md`、`palette-consumer.md`、`surface-hunt.md` …），再 `grep -rln` 关键词兜底。
4. **只写报告里有的数字**：读命中的 §0/§1/结论表；`new_verify` 以真实路径开头，后接一句可复核断言，≤160 字。
5. **机器自检**（不是人眼过一遍）：`out/verify_repair_check.py` 对 105 条逐条检查
   - id 集合与当前 105 条占位完全一致；
   - 长度 ≤160；
   - 首路径**存在**；
   - 断言里的每个十六进制/十进制数字，必须能在被引文件正文里找到（数字归一化：逗号、前导零；`.BIN` 允许用文件字节数；"N 行"允许用该文件行数）。
   结果：**103/105 全过 + 2 条 `EVIDENCE-MISSING`（按设计跳过）= 105**。

---

## 5. 复核方式（别人怎么验）

一条命令（只读，不改任何文件）：

```bash
export PYTHONIOENCODING=utf-8
python out/verify_repair_check.py
```

期望输出：

```
placeholder ids: 105 patch items: 105
missing in patch: []
extra in patch: []
OK items: 103 / 105 | EVIDENCE-MISSING: 2
LEN>160: []
PATH FAIL: []
TOKEN MISS:
```

应用补丁（由 lead 执行；**必须带 old_verify 条件**，否则会覆盖 lead 期间的新修复）：

```python
import json
led = json.load(open('_todo.json', encoding='utf-8'))
patch = {x['id']: x for x in json.load(open('out/verify-repair.json', encoding='utf-8'))['items']}
n = 0
for it in led:
    x = patch.get(it['id'])
    if x and it['verify'] == x['old_verify']:
        it['verify'] = x['new_verify']; n += 1
json.dump(led, open('_todo.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('applied', n, 'skipped', len(patch) - n)
```

---

## 6. 边界与自披露

1. **台账在我工作期间被 lead 并发修改**：21:14 是 138 条 / 108 条占位；21:19 变为 142 条 / 107 条；最终快照 105 条占位。T80、T44、T105 已被 lead 用真实证据替换（分别引 `docs-digest.md`、`hardware-runbook.md`、`check_loader.py`），本补丁**主动剔除这 3 条**，避免覆盖更新的证据。补丁的 `old_verify` 固定为那句 150 字占位文本，应用时必须先比对。
2. **一处 mtime 副作用（如实披露）**：我在核 T07 的"选址不重叠断言"时跑了 `python kit/memplan.py --check`。该命令按设计会重写 `out/gx9_memplan.json` 与 `reports/gx9-memory-map.md`（生成器自述"勿手改，重跑即覆盖"）。两份文件由同一输入、确定性生成、正文无时间戳；`out/gx9_memplan.json` 重写前后均为 **17,312 B**，报告头部输入 sha256 未变。**但我没有留改前 hash，无法逐字节证明**。若 lead 要求严格零改动，请以备份重跑比对为准；这是我本轮唯一越界写操作。
3. **未改 `status`**：105 条原状态原样保留（98 done / 7 open），关/重开是 lead 的决定。
4. **`new_verify` 是"一句话出处"不是"完整证据链"**：它保证"路径存在 + 数字能在该文件里读到"，语义对应由我逐条目验；它不替代报告本身的论证。
5. **T85 的扫描**：用 `secrets/gx9_key.hex` 的 16 B 在 `reports/` 做精确匹配与超串匹配，命中 0；报告只写指纹 `527bb069…`，不含 key 值。
