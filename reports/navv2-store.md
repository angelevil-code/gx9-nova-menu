# v2：编辑 + 持久化（navv2）

> 2026-12-08 00:45 · lead 集成并验证 · **未上真机**

## 是什么

`out/GX9LDR_NAVV2.BIN` **201,172 B / sha256 `32310fd3…`**（两次构建同哈希）

在 `navanav`（EDIT 版，已真机验证过"能按"）的基础上，加入 **`navlib/nav_store.c`**：
四个 UI 设置（`LANG_IDX` / `MENU_STYLE` / `S9_GUIDE` / `ACCENT`）在**释放前写进 `a:\NOVAUI.CFG`**，
下次开机读回。

## 集成（5 处，全在 `v2-store-edits.patch`）

| # | 位置 | 改动 |
|---|---|---|
| 1 | 头部 | `#include "nav_store.h"` |
| 2 | `nav_confirm_edit()` | 确认改值时 `nav_store_set(row, ui_value_get(row))`（在清 `nav_edit_row` **之前**）|
| 3 | 新增 `nav_persist()` | `if (nav_store_dirty()) nav_store_save();` |
| 4 | **两个释放点** | 预算耗尽 / BACK 释放，都先 `nav_persist()` 再 `unhook()` |
| 5 | `entry()` | `nav_store_load()` + **只有当文件真的读到了才应用** |

### 第 5 条为什么有条件

`nav_store` 的默认值是 `(0,0,1,0)`，而页面自己的默认是 `(1,0,1,0)`（Language 行默认选第 1 项）。
如果无条件应用，**第一次开机就会把语言行从 1 悄悄改成 0**。所以：

```c
nav_store_load();
if (nav_store_stats[1] == 0u) {      /* stats[1] = 读失败次数；0 = 卡上真有可用文件 */
    for (iw = 0; iw < NAV_STORE_N && iw < ui_row_count(); iw++) { ... }
}
```

## 证明链（不是"看起来对"）

`check_navanav.py` 用**两跳**逐字节验证：
```
novanav.c ──novanav-edits.patch(10 hunk)──> navanav.c ──v2-store-edits.patch(5 hunk)──> navv2/navanav.c
```
每一跳都是"基线 + 补丁 == 目标文件"的**逐字节相等**，且 hunk 数被断言（多一个静默 hunk 会立刻失败）。

## 测试（`test_navv2_store.py`，5 个场景）

| 场景 | 断言 |
|---|---|
| **S1** 卡上无文件、未改动 | 不写文件；值保持**页面默认** `[1,0,1,0]` |
| **S2** 无文件 → SET/DOWN/SET/BACK | 写出 44 B，含四个键，`LANG_IDX=2`；**下一次开机读回** `[2,0,1,0]` |
| **S3** 卡上有值 `[3,1,0,3]` | 开机生效；**光开机不重写文件** |
| **S4** 越界 / 乱码 / 超大文件 | 不崩、值落回合法范围 |
| **S5** `LANG=zh` / 注释 / `THEME=2` | 保存后**逐字节保留**（i18n 从同一文件读 `LANG`）|

全部通过。S5 尤其重要：`p_file_write` 会截断文件，如果没有"读旧→改四行→整体写回"，
一保存就会把 `LANG=zh` 删掉，中文界面会在下次开机变英文。

## 门禁

```
sh port/gx9/navv2/build_navanav.sh
  214 checks, 0 failed        (静态：两跳证明链、合并符号、栈预算…)
  385 checks, 0 failed        (交互/EDIT：SET 进编辑、改值、只重画该行+预览…)
  PASS -- 持久化 5 场景
  124 checks, 0 failed        (novahold 回归，KEYADDR=0)
  PASS  -> 201172 B, sha256 32310fd3…
```

并已并入 `sh verify_all.sh`（一条命令 16 道门禁）。

## 还没做的

1. **多页面**：`navlib/nav_pages.c` 已交付（4 页 / 17 行 / 76 值），**未集成** —— 需要改 `ui.c` 的页面模型
2. **值驱动真实行为**：现在改值只改显示，不改相机
3. **真机验证**：本报告所有结果都是离线的

## 上机判据

卡包 `桌面\GX9卡-编辑+保存\`：

1. 插卡 → 出界面 → 下键选第 2 行 → SET 进编辑 → 上下改值 → SET 确认 → Fn2 退出
2. 关机取卡：**卡上应多出 `NOVAUI.CFG`**，内容含 `LANG_IDX=` 等四行
3. 再插一次卡：**第 2 行应该还是你改的值** ← 这就是持久化的验收
4. 日志 `NOVAHOLD.LOG` 里应有 `mode= val= edits=`
