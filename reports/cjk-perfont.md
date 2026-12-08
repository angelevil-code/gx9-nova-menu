# 逐字号字型打包（cjk-perfont）

> 2026-12-08 00:30 · lead 接手完成（原 agent 中途失败，实现已写完、缺 zh.txt 标注）

## 问题
`mklang.py` 原来把**每条翻译的每个汉字加进所有启用字号**：
```python
chars = set(''.join(tr.values()))       # 全局
need  = [c for c in chars if ...]       # 每个字号都拿全量
```
成本 = 5 个字号之和 = **869 B/字**。加入新页面标签后块涨到 **100,552 B**，
而 `i18n_pack.c:36` 的 `LANG_MAX = 65,536 B` —— 超了**整块拒载、界面全变英文**。

## 修法：`@font` 指令（每条翻译只进它被绘制的字号）
```
@font F_ROW F_XS   行标签（列表用 F_ROW，预览小标题 caption 用同一个串、F_XS）
@font F_MD F_LG    值（列表用 F_MDB 借 F_MD，预览大值用 F_LG）
@font F_LG         页标题
@font F_SM         帮助文字
```
没有 `@font` 的条目仍进所有启用字号（兼容老文件）。
`F_MDB`/`F_XL` 永不打包（`i18n.c` 借用 `F_MD`/`F_LG`）；`F_S9L` 本页从不绘制。

依据是 `ui.c` 的绘图点（已逐行核对）：
`ui.c:176` 标签 F_ROW、`:202` caption 用**同一个 label 串**、`:177` 值 F_MDB、
`:189` 预览大值 F_LG、`:151` 页标题 F_LG、`:196/:201` 帮助 F_SM。

## 结果

| | 改前 | 改后 |
|---|---|---|
| 翻译条数 | 13 | **32** |
| 块大小 | 35,344 B（13 条）| **36,876 B（32 条）** |
| 文件 | 35,396 B | **36,928 B** |
| 余量（65,536）| 30,140 B | **28,660 B** |
| 字形数 | 5 字号 × 41~69 字 | F_XS 68 / F_SM 28 / F_MD 6 / F_LG 16 / F_ROW 71 |

**翻了 2.5 倍的内容，文件只大了 1.5 KB。**

## 顺带修的
1. `en.txt` 缺 4 个串（`Long Shtr NR` / `Shutter Type` / `AF/AE Lock` / `Bracketing`）——
   这些是我们页面自己的行（来自 `natmenu_table.inc`），已补进 `port/gx9/cjk/lang/en.txt` 并注明来源
2. `i18n_pack_host.c:122` 的断言过期：它用"语"(U+8BED) 验证 `F_MDB` 借 `F_MD`，
   但"语"现在只进 F_ROW/F_XS（标签）。改成"开"(U+5F00) —— 那是**值**，确实由 F_MDB 绘制

## 验证
```
python port/gx9/cjk/mklang.py out/cjk/NOVALANG.BIN   → 36,928 B，fits，28,660 B spare，STALE 0
python port/gx9/nova_ui/test_i18n_pack.py            → PASS (0 failures)
python port/gx9/novahold/test_novahold_zh_oracle.py  → PASS（345,600 px 0 差异）
```

## 留给以后
- 值、帮助之外的字号（F_S9L）仍未使用
- 若将来翻译变多，先看 `F_ROW`（255 B/字）——它是最贵的常用字号
