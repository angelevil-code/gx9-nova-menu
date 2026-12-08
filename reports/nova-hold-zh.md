# NOVAHOLD_ZH：冻结交换 + 中文 NOVA 界面（合成产物）

> 生成：2026-12-06 · 角色：lead（在 `nova-hold` 与 `cjk-pack` 两条线上做合成）
> 前提产物：`out/GX9LDR_NOVAHOLD.BIN`（冻结+英文，`reports/nova-hold.md`）
> 　　　　　`out/GX9LDR_NOVAUI_ZH.BIN`（中文 i18n，`reports/cjk-fit.md`）
> 本文只讲**合成那一步**：把两个已验证的半个载荷连成一个，并把新引入的风险测掉。

---

## 0. 一页纸

| 项 | 值 |
|---|---|
| 产物 | **`out/GX9LDR_NOVAHOLD_ZH.BIN`** |
| 大小 / sha256 | **195,864 B** / `00098a09…412a4e7d` |
| 可复现 | 连跑两次构建 → **同一 sha256** `[O]` |
| 做法 | 把 `ui_i18n.c`（英文桩）换成 `port/gx9/nova_ui/i18n_pack.c`（读 `a:\NOVALANG.BIN`），其余一行不改 |
| 静态门槛 | `check_novahold.py` 全过；`gfx.c`/`assets.c` 上游 sha256 不变 `[O]` |
| 语言层 | 主机断言 **18/18**（`test_i18n_pack.py`）`[O]` |
| **差分验证** | 同一载荷、唯一变量是语言包：带包 vs 不带包，画面差 **24,393 字节** `[O]` |
| **逐像素 oracle** | 与独立中文 oracle 比对：**345,600 像素，0 差异**；负控（无包）必须不匹配 `[O]` |
| 钩子行为 | 漏斗被打补丁；3 次抑制：`egl=0`、`submit=0`、`eglw=3`、帧索引 `1→1` `[O]` |
| 英文回退 | 不放语言包 → 照常出英文页 `[O]` |
| 上机包 | `out/bench/card-L3-hold-zh/`（`GX9LDR.BIN` + `NOVALANG.BIN` + `NOVAUI.CFG`） |

---

## 1. 合成方式：只换一个源文件

`build_novahold_zh.sh` 是从 `build_novahold.sh` **机器替换**出来的（不手抄，避免抄错），
三个实质差异：

```
clang ... -c ui_i18n.c          →  clang ... -c ../nova_ui/i18n_pack.c
"$OUT/ui_i18n.o"                →  "$OUT/i18n_pack.o"
英文像素 oracle 的 unicorn 测试  →  差分测试 test_novahold_zh_diff.py
OUT=out                          →  OUT=out_zh   （否则会覆盖英文版的 build-info）
```

`check_novahold.py`（静态）原样复用 —— 它的判据与语言无关。

---

## 2. 为什么用差分测试，而不是再写一个中文像素 oracle

英文页已有像素 oracle（113 断言），语言层已有 18 条主机断言。
合成真正新增的不确定性只有一条：**加了钩子之后，页面像素会不会变**、以及**钩子在中文页下是否照常**。

所以让**同一个载荷**跑两次，唯一变量是卡上有没有 `NOVALANG.BIN`：

| 跑法 | 结果 |
|---|---|
| 有语言包 | 画中文页；漏斗被打补丁；3 次抑制 `egl=0/submit=0/eglw=3/索引 1→1` |
| 无语言包 | 画英文页（回退）；其余同上 |
| **两者画面差** | **24,393 字节** ← 证明中文真的进了像素，而不是只改了 `tr()` 的返回值 |

这正好符合 `HW-SESSION-LOG` 的第 1 条经验：**一次只改一个变量**。

> 诚实边界：本测试证明的是**合成正确性**（钩子不干扰页面、中文确实改变输出），
> 不是"中文页与某个独立中文 oracle 逐像素相等"。后者需要再写一个中文渲染 oracle —— 见 §5。

---

## 3. 过程中踩的两个坑（都已修，记下来防复发）

### 坑 ①：载荷用了 `p_fseek`，而 unicorn 测试环境**没有模拟 `fs_seek`**

第一版 `i18n_pack_load()` 用 `p_fopen → p_fread(8) → p_fseek(off) → p_fread(size)` 定位语言块。
在主机测试里全过（主机版 `p_fseek` 是我自己写的 stdio），但在 unicorn 里
`fs_seek`（`0x04209C64`）**不在 harness 的 hook 表里** → 执行到未映射代码 → 返回垃圾 →
`s_nents = 0`，页面照旧英文，**而所有断言都"通过"**（因为差分测试当时还没写对）。

**修法**：整文件一次读进 64 KiB 缓冲，块在缓冲里就地解析，**不再调用 `p_fseek`**。
顺带多一道边界：`off + size ≤ 已读字节数`，超过就拒收（英文保留），不截断。

诊断方法（值得复用）：从 ELF 符号表取 `nents` / `g_tried` / `i18n_stats[]` 的地址，
在 unicorn 里直接读这几个变量 —— 比看日志猜快得多。

### 坑 ②：`build_ui_zh.sh` 的红线检查一开始写错了

第一版在**整张镜像**里裸搜字节找 `0x40000000` / `0x70` —— 在 192 KB 的字体数据里必然撞上，
于是误报两条 FAIL。第二版改成扫 `.text` 的 4 字节对齐字，又撞上指令编码。

**正确做法**（照 `check_ui.py` 的语义）：只认**被 materialise 的常量** ——
`movw/movt` 立即数 + `ldr rX,[pc,#imm]` 从字面量池读出的字。
改完 124 个常量里无一违规。

---

## 4. 上机步骤（**必须在 L1 通过之后**）

```
卡根放：GX9LDR.BIN（本产物）+ NOVALANG.BIN + 可选 NOVAUI.CFG(LANG=zh)
正常开机（不按键、不插 USB）→ 等 20–25 s → 电源开关关机 → 取卡看 NOVAHOLD.LOG
```

判据：
1. 屏幕出现**中文**的 NOVA `Interface` 页（语言 / 菜单样式 / S9 菜单辅助线 / S9 选中颜色 / 强调色，
   取值 简体中文 / 开 / 黄色）；
2. 页面**稳定不闪**（冻结生效）；
3. `NOVAHOLD.LOG` 里 `verdict=`、`frames=`、`suppressed=` 与 L1 的判据一致。

> 本页只有**行标签与取值**是中文：帮助文字（`F_SM`）与标题（`F_LG`）**故意保持英文** ——
> 这两个字号没有 CJK 字形包，翻了只会显示 `?`。详见 `reports/cjk-fit.md §2`。

---

## 5. 还差什么

1. ~~**中文页的独立像素 oracle**~~ **已完成**（2026-12-06 本轮补）：
   `port/gx9/nova_ui/ui_oracle_zh.py` 把字形包并进字体、在 `text16`/`text_w`/`caption` 三处做 `tr()`，
   用与英文页同一套 `gfx.c` 再实现画中文页；`test_novahold_zh_oracle.py` 与载荷逐像素比对：
   **720×480 = 345,600 像素，0 差异**；负控（不带包）必须**不匹配**中文 oracle，证明 oracle 不是自证。
2. **冻结帧所有权**（继承自 `nova-hold`）：GUI/plane A 仍可能写 front，`intact` 只测不防。
3. **真机验证**：相机未接线，以上全部是离线证据。

### 5.1 这个 oracle 抓到的第一个真问题（值得记）

第一次逐像素比对在 **x 557–641 / y 415–423** 差了 416 个像素：oracle 画了 8 个字母的 `LANGUAGE`，
载荷只画了**两个 `?`**。

根因不是载荷错，是**我的 oracle 错**：`gfx.c:199` 写明 `g_upper()` 是"**对已翻译文本**做大写"，
所以正确顺序是 **先 `tr` 再 upper**。中文下 `tr("Language")` = "语言" → upper 不变 →
用没有 CJK 包的 `F_XS` 画 → 两个 `?`。oracle 当时反了顺序（先 upper 成 `LANGUAGE` 再 tr，
而 `LANGUAGE` 不是包里的 key → 原样画英文），于是多画了 6 个字母。

**这条只有逐像素比对能发现** —— 差分测试（24,393 字节）看不出来。
修法：patch `Page.caption`（它不在 `Canvas` 上，我第一次还 patch 错了类），在 upper 之前先 `tr`。

---

## 6. 出处

| 结论 | 出处 |
|---|---|
| 195,864 B / sha256 / 两次构建同哈希 | `out/novahold_zh/build-info.txt`；本轮实跑 |
| 差分 24,393 字节 | `python port/gx9/novahold/test_novahold_zh_diff.py --zh … --ui …` |
| 钩子 3 次抑制、索引不变 | 同上 §1 |
| 语言层 18/18 | `python port/gx9/nova_ui/test_i18n_pack.py` |
| `fs_seek` 未被 harness 模拟 | `port/gx9/novahold/test_novahold_unicorn.py:77-80`（hook 表里没有 FS_SEEK） |
| materialised 常量的正确语义 | `port/gx9/nova_ui/check_ui.py:360-368` |
| 中文覆盖范围与预算 | `reports/cjk-fit.md §2/§3` |
| 冻结交换机制与风险 | `reports/nova-hold.md` |

---

## 7. lead 补记（2026-12-06 后续轮）：把"测"变成"修"

`reports/nova-hold.md` 把 **冻结帧所有权** 列为最大风险：冻结只拦住固件的**交换**，
拦不住别的写者（GUI 任务、非我们拥有的 plane）往扫出缓冲里写。此前载荷只**测**
（`intact=ok/n`），坏了就坏着，默认 `RERENDER=0` 时永不修。

本轮加了 `REPAIR`（**默认 1**）：

```
每 8 次交换的采样点发现 hash 不符  →  当场 re-compose 该帧  →  repairs++
```

- **代价只在真坏时付**：`RERENDER=1` 是每帧重画（相机上 ~25 ms/帧），`REPAIR=1` 是坏了才画；
- `intact_ok` 仍只统计"从未被破坏"的采样，所以日志不会因为修好了就假装没坏过；
- 日志新增 `repairs=` 字段。

### 7.1 证据（`test_novahold_repair.py`，已进两个构建的门槛）

```
1) 载荷合出页面              → 记下 pristine
2) 往冻结帧里写 4 KiB 0xA5   → 帧确实坏了
3) 驱动到采样点              → 页面列 0..719 逐字节恢复 == pristine
4) 最终日志                  frames=9 suppressed=8 intact=0/1 repairs=1
负控 REPAIR=0               → 涂鸦留着，repairs=0
```

> 比对只覆盖 **x < 720**（我们拥有的页面列）：扫描行是 1280 px 宽，
> 剩下 560 px 我们**从不声明**，`compose()` 也不写 —— 第一版测试比了整行，在 x=720 处假失败。

### 7.2 仍未解决的部分

`REPAIR` 是**事后补救**，不是**防止**：如果固件每帧都写 front，我们会每 8 帧重画一次（可见撕裂）。
真正需要的是 `reports/nova-hold.md` 说的三件套后两件 —— 可见性 applier + 平面源钉住（台账 **T147**），
它们要**先测出 applier 的记录 `v[0..10]` 布局**，离线拿不到，必须上机。

产物（重建后不变）：`out/GX9LDR_NOVAHOLD.BIN` 176,872 B `a7c77be8…`；
`out/GX9LDR_NOVAHOLD_ZH.BIN` 195,956 B `6c26099b…`。
