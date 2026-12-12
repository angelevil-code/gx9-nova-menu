# i18n-navy — navv19 中文补充包（navv18..navv19 新增界面文案）

2026-12-11。只做语言包，**不改 `port/gx9/navv19/` 的 C 源与 BIN**。

## 交付物

| 文件 | 说明 |
|---|---|
| `lang_extra_navy.txt` | 36 条新增英文源串（mklang 的 FNV 查表键；本目录专用 catalogue） |
| `lang_zh_navy.txt` | 36 条中文，按 `@font` 分组（F_LG / F_ROW F_XS / F_MD F_LG F_SM / F_SM） |
| `mklang_navy.py` | 包装 `port/gx9/cjk/mklang.py`：catalogue = en.txt + navv9 extras + navy extras；zh = zh.txt + navv9 extras + navy extras；LANG_MAX=128 KiB。`--base-only` 必须逐字节复现 navv19 原包 |
| `inventory.py` | 可见串盘点器：920 条 C 字面量 → 260 条可见（259 个不同英文）；`--pack` 可对比任意包 |
| `verify_navy.py` | 204 项 Python 断言 + 98 项 host C 断言（见下） |
| `host_navy.c` | 把 **navv19 的 `i18n_pack_v8.c` 原样**编到主机，验证 tr()/字形/英文兜底 |
| `mk_card_navy.py` | 生成 `out/GX9卡-navv19-中文/`（navv19 BIN 原样 + 新包 + navv19 写-最小 CFG） |
| `make_preview.py` | 用**包内字形位图**画 `out/i18n-navy/preview-zh.png`（36 条预览） |
| `export_table.py` | 生成 `visible-strings.tsv`（全部 260 条可见串的中英对照账本） |
| `visible-strings.tsv` | 盘点账本：kind / english / zh / before / after / where |

产物（仓库根目录）：

- `out/NOVALANG_NAVV19_ZH.BIN` — **86,564 B**，sha256 `a566cc281c90853b3445e1e69c6e93bde727113d1b9b1c196d2a89fe44410a9f`
- `out/GX9卡-navv19-中文/` — `GX9LDR.BIN`（=navv19 BIN，未改）/ `NOVALANG.BIN`（新包）/ `NOVAHOLD.CFG`（navv19 写-最小）/ `怎么用.txt`
- 报告：`reports/i18n-navy-2026-12-11.md`

## 用法

```bash
# 1) 复现 navv19 原包（必须 7a5365dd…fc1f）
python port/gx9/i18n-navy/mklang_navy.py --base-only out/i18n-navy/_baseline.bin

# 2) 生成新包
python port/gx9/i18n-navy/mklang_navy.py out/NOVALANG_NAVV19_ZH.BIN

# 3) 盘点 / 出账本
python port/gx9/i18n-navy/inventory.py --json out/i18n-navy/inventory.json
python port/gx9/i18n-navy/inventory.py --pack out/NOVALANG_NAVV19_ZH.BIN --json out/i18n-navy/inventory-zh.json
python port/gx9/i18n-navy/export_table.py

# 4) 测试卡
python port/gx9/i18n-navy/mk_card_navy.py --force

# 5) 全量验证（204 Python + 98 host C）
python port/gx9/i18n-navy/verify_navy.py

# 6) 预览图
python port/gx9/i18n-navy/make_preview.py
```

## 关键结论

- **所有可见串都走 i18n**：`navv19` 的每个绘制点最终都调用 `repo/developer/src/gfx.c` 里带
  `tr(s)` 的 11 个 `g_text*`/`g_upper` 之一，`text16()` 是 `static`，无人绕开。因此本轮
  **需要改 C 的硬编码串 = 0**；“缺中文”纯粹是语言包缺条目，不是代码问题。
- **36 条新增文案**全部进包（36 条新 id），86 条旧译文逐条不变，391 个旧字形逐字节不变；
  包只多了 36 条文本 + 66 个字形，块 86,512 B，128 KiB 上限余 44,560 B。
- **英文兜底**用 navv19 原 `i18n_pack_v8.c` 在主机验证：缺文件、垃圾、截断、坏 LBLK、
  超限块 5 种都整块拒载，`tr()` 返回同一个英文指针；包内未翻译串同样原样返回英文。
- **日志仍为英文 ASCII**：`wl_class_name()` 的 `whitelisted/blacklist/waitbench/unproven/
  strict/preview` 是日志字段，不翻译；界面中文由 `wl_help()/wl_toast()` 的整句承担。
- **150 条可见串仍英文**：相机页 0/9/2/3 的行标签（69）与值（81）。不在本轮清单内；仅标签一项
  就需要约 95 KB 字形（估算），超过 128 KiB 包的 44.5 KB 余量，故不做（见报告 §7）。
- 真机未跑；像素只做了包内字形预览，没有相机屏幕实拍。

## 合并到后续 navv 构建

1. 无需 C 补丁。把 `NOVALANG_NAVV19_ZH.BIN` 作为卡根 `NOVALANG.BIN` 即可（BIN 内已有
   读取路径 `a:\NOVALANG.BIN`，`LANG_MAX=128 KiB`）。
2. 若要让 navv23+ 的构建自己产出这个包：把 `lang_extra_navy.txt` / `lang_zh_navy.txt`
   拷进该版本目录，用同款 wrapper（合并 navv9 的两个 lang 文件 + 这两个）生成，
   并更新该版本 `mk_cards_*.py` 的 `PACK_LEN/PACK_SHA`。
3. 若 navv19 的英文源串被改，FNV 键会变，条目会 STALE；`verify_navy.py` 的
   “key 是 navv19 的字面量”断言就是防这个的。

---

# 2026-12-12：navv34 LUT 补充包（145 条）

上一节是 navv19 的包（122 条）。这一节是**同一个目录**里的第二份交付：把 navv21/22/23/25/32/33
新增的 **23 条**产品文案补进中文包，目标固件共 145 条。**不改任何 C、不改 `navv*/`。**

## 交付物

| 文件 | 说明 |
|---|---|
| `lang_extra_lut.txt` | 23 条新增英文源串（FNV 键），按功能分节，写明哪版画哪些 |
| `lang_zh_lut.txt` | 23 条中文，按 `@font` 分组（F_LG / F_MD / F_SM / F_ROW+F_XS / F_MD+F_LG+F_SM） |
| `mklang_lut.py` | 包装 `port/gx9/cjk/mklang.py`：catalogue = en.txt + navv9 + navy(36) + lut(23)；`--base122` 必须逐字节复现 122 条包（`a566cc28…10a9f`）；`LANG_MAX=128 KiB` |
| `scan_lut.py` | 4 棵树的全量 C 字面量扫描 → 未译候选（带调用点），用于确认"没有漏掉的界面串" |
| `inventory_lut.py` | 单棵 navv3x 树的**可见串模型**（页面表 + 页尾宏 + ui.c 绘制点 + toast + 白名单 + 释放通知） |
| `host_lut.c` | 把 **navv34 的 `i18n_pack_v8.c` 原样**编到主机（只换 4 个卡原语为 stdio） |
| `verify_lut.py` | 135 项断言（A 来源 / B 内容 / C 字形 / D 宽度 / E 英文兜底 / F 日志 ASCII / G 未改树） |
| `navv-src-sha256.txt` | 开工前记录：`navv31/33/34/35` 全部 260 个 `.c/.h/.S/.ld` 的 sha256 |

产物（仓库根目录）：

- `out/NOVALANG_NAVV34_ZH.BIN` — **95,744 B**，sha256 `aba3adb5b337aa91635d9ee57d2636345d2791477b3bc44a187734192ddbbff2`
  （块 95,692 B / 145 条 / 128 KiB 余 35,380 B）
- 报告：`reports/i18n-lut-2026-12-12.md`

## 用法

```bash
# 1) 复现 122 条基线（必须 a566cc28…10a9f）
python port/gx9/i18n-navy/mklang_lut.py --base122 out/i18n-lut/_base122.bin

# 2) 生成 145 条新包
python port/gx9/i18n-navy/mklang_lut.py out/NOVALANG_NAVV34_ZH.BIN

# 3) 盘点 / 扫描 / 全量验证（135 项）
python port/gx9/i18n-navy/inventory_lut.py --nav port/gx9/navv34
python port/gx9/i18n-navy/scan_lut.py
python port/gx9/i18n-navy/verify_lut.py
```

## 关键结论

- **23 条**新增：11 条 navv31/34/35 会画（`Exit NOVA` / `SET: restore…` / 释放通知三行 /
  `Restored: OK` / `Probe: display only` / `PS probe: ok|no effect` / `Strength not saved` /
  `Rollback failed` / `Rolled back`），**12 条只有 navv33 画**（`LUT slot` / `Slot 0..7` /
  `Bad slot` / `No LUT file` / `Missing slot: NOVALUT`）——一份包同时服务两种卡，验证里断言
  navv34 不画那 12 条。
- **2 条故意不译**：`Restored: CHECK`（只会以 `Restored: CHECK (n)` 动态串出现，精确匹配查不到）、
  `NOVA 22`（版本标签，F_XS 48 px）。英文兜底在主机 C 上逐条验证。
- **宽度最大**：`NOVA removed. Camera restored.` → 「NOVA 已卸载 相机已恢复」= **295.5 px**（F_LG，框 608）。
- 旧 122 条译文与 457 个旧字形**逐字节不变**；新增 45 个字形。
- **真机未跑**；卡上用法：把 BIN 改名 `NOVALANG.BIN` 放卡根。
