# navv4 — NOVA-GX9 载荷（v3 + 两个缺陷修复 + 两页新菜单 + OSDOFF）

本目录是**纯新增**产物：`port/gx9/navv3/` 的完整副本作为起点，只改本目录内的文件。
`navv2/`、`navv3/`、`novahold/`、`novanav/`、`hookdraw/`、`repo/` 全部是只读输入；
`build_navv4.sh` 在构建前后各校验一次受保护目录清单（`out/protected-before.txt`，476 个文件的
路径/大小/mtime）和已发布 BIN 的 sha256，任一变化即拒绝出包。

- 产物：`out/GX9LDR_NAVV4.BIN`（GXLD，入口 `0x00A13009`，Thumb）
- 构建：`sh port/gx9/navv4/build_navv4.sh`
- 证据：`port/gx9/navv4/out/build-info.txt`、`navanav.disasm.txt`、`navanav.readelf.txt`

## 与 v3 的差异

| # | 差异 | 代码 | 测试 |
|---|---|---|---|
| A | `KEY_PREV`/`KEY_NEXT` 只在 NAV 生效；EDIT 下忽略并计数 `pageblocked=` | `navanav.c: nav_page_step()` | `test_navv4_edit.py` E13 |
| B | 空卡首次加载把页面当前值 adopt 成 store 基线；SET 确认 commit；空卡不改值不写盘、SET→SET 写出页面值 | `navanav.c` 入口/`nav_confirm_edit()`、`nav_store_v4.c/h` | `test_navv4_store.py` S1–S8 |
| C | 菜单 4 页 → 6 页、17 行 → 28 行、76 值 → 121 值 | `nav_pages_v4.c/h`、`ui.c`、`ui.h` | `test_navv4_pages.py` P1–P6 |
| D | 新增 CFG `OSDOFF=0/1`（默认 0）：关掉相机 OSD 平面（AF 网格/四箭头），保留我们的画面 | `osd_off.c/h`、`stubv.S`、`osd_stub.ld`、`blobv.S`、`navanav.c` | `test_navv4_osdoff.py` O0–O4 |

键位、hook、卡片契约、日志文件名、帧缓冲策略与 v3 完全一致；`KEY_PREV/KEY_NEXT` 默认仍为 0
（GX9 左右键位未实测），`OSDOFF` 默认 0（不安装任何东西）。

## C. 新增的两页（全部有上游出处）

页面顺序：0 Interface / 1 Image Quality / 2 Exposure / 3 Focus / **4 Video** / **5 Overlays**。

### 页 4 `Video`（8 行）

上游 `repo/developer/src/pages.c:270  static const page pg_video = {"Video", ...};`，
行表 `pages.c:185-197 it_video[]`。

| 行 | 上游行 | 值列表 | 上游值列表 |
|---|---|---|---|
| Remove 29:59 limit | pages.c:186 | OFF / ON | pages.c:221 (ONOFF2) |
| Hidden quality | pages.c:187 | Camera menu, FHD 60p 200M ALL-I, …, FHD 30p 50M（9） | pages.c:178 (VQN) |
| 4K bitrate (experimental) | pages.c:188 | Camera (100), 125 Mbps, 150 Mbps, 200 Mbps | pages.c:174 (BR4K) |
| Open gate | pages.c:189 | Off, 4:3 24p | pages.c:175 (GATE) |
| 4K 24p | pages.c:190 | Off, 24.00p (crop), 23.98p full width, 24.00p full width | pages.c:179 (C24) |
| Ultraviolet | pages.c:191 | OFF / ON | pages.c:221 |
| Synchro Scan | pages.c:193 | OFF / ON | pages.c:221 |
| Auto level control off | pages.c:196 | OFF / ON | pages.c:221 |

### 页 5 `Overlays`（3 行）

上游 `pages.c:273  static const page pg_over = {"Overlays", ...};`，行表 `pages.c:201-204 it_over[]`。

| 行 | 上游行 | 值列表（上游行） |
|---|---|---|
| Frame guide | pages.c:202 | Off, 2.39:1, 2:1, 1.85:1, 16:9, 4:3, 1:1, 4:5, 9:16（pages.c:198） |
| Outside the frame | pages.c:203 | Off, 20%, 40%, 60%, 80%, Black（pages.c:199） |
| Safe area | pages.c:204 | Off, 90% (action), 80% (title)（pages.c:200） |

所有英文串必须与上游**逐字节相同**：语言包按 FNV-1a 哈希查表（`i18n.c:30`），改词即掉回英文。
中文词条追加在 `port/gx9/cjk/lang/zh.txt` 末尾（新增 13 条，未改动任何已有行）；
页面标题/行标签分别打包进 `F_LG` / `F_ROW F_XS`，`test_navv4_pages.py` P5 会验证
“每个标题/标签都有译文且每个码点在绘制字号里有字形”，P6 验证两页可达、可翻、越界被钳制。

## D. OSDOFF（相机 OSD 平面开关）

**结论来源**：`reports/osd-deep-2026-12-08.md`、`out/osd-deep/verify_osd_plane.py`（7/7 PASS）。

- 相机对焦点网格/四箭头画在**第 4 块平面（OSD 平面）**，由可见性 applier `0x0407F9AA` 的
  `v[8]` 控制：`v[8]=0` → 清 `0x05EE5DE4+0x1CC` 的 bit0；UI 平面 `+0x190` 和 UI 源 `+0x120`
  （我们的帧）不受影响。`v[7]` 是 UI 平面，**永不修改**。
- `OSDOFF=0`（默认）：不安装可见性 hook、不写 trampoline、不读影子块，显示路径与 v3 逐字节一致
  （O0 用同一份 A1 dump 对比 navv3/navv4 的 0x400 影子块 + applier 原始字节）。
- `OSDOFF=1`：在 `0x03E9F0C8`（交换 stub 之后的 28 B loader-slot padding）安装
  `stubv.S`，把 `0x0407F9AA` 前 4 字节改成 B.W；filter 只在 `v[0]==0`（LCD）时写 `v[8]=0`，
  其余 v[1..7]/v[9] 一律不动。
- **arm 时重放**：applier 只在固件缓存 mask 变化时执行。`osd_off_install()` 先以未 armed 状态
  调一次真实 builder `0x0406C2B2(out=0, force=1)` 捕获固件自己的 11 字记录（保存在
  `last_v[2][11]`），再 armed 后通过**已打补丁的入口**重放该记录，并回读 `+0x1CC` 验证 bit0=0、
  回读 `+0x190`/`+0x120` 验证未变。
- **退出/失败 disarm**：release/失败路径 `osd_off_disarm(1)` 先 replay 最后一次固件记录恢复 OSD 平面，
  再恢复 applier 原始 4 字节；**28 B trampoline 不擦**（P0-1：固件只做本核 ICIALLU，另一核 I-cache
  可能仍持有 B.W，擦成 0xFF 会让它当场崩）。下一次 `osd_off_install()` 用 `osd_off_slot_matches()`
  原地收养并改写 hook 字面量；只恢复属于我们的站点字（`osdrel=` 0 / 0x41 / 0x42 / 0x43 如实上报）。
  任何安装/回读失败一律不写/回滚，返回 `OSD_WHY_*` 码；失败不会影响菜单本身，只记录
  `osdoff=0 osdst=<code> osdsite=<字>`。
- **日志**：`osdreq=`（CFG 请求）、`osdoff=`（本次安装成功过）、`osdarm=`（当前是否 armed）、
  `osdst=`（0=OK，其余为失败码）、`osd0=0x%08X`（日志时刻 `0x05EE5DE4+0x1CC` 的值；disarm 后
  就是恢复后的值）、`osdsite=0x%08X`（install 读到的 applier 原字）、`osdrel=`（恢复判定：
  0=已恢复并回读 / 0x41=回读不符 / 0x42=不是我们的字、未写 / 0x43=从未打补丁）。

卡片开关：

```
OSDOFF=1
```

测试（`test_navv4_osdoff.py`，真实固件 builder/applier + A1-liveview 影子块）：
O0 OSDOFF=0 与 navv3 影子块逐字节相同；O1 LCD 下 `+0x1CC` bit0=0 且 `+0x190/+0x120` 不变；
O2 EVF/out!=0 时 filter 不改 `v[8]`，且与 stock applier 结果一致；O3 BACK 退出后 `+0x1CC`
恢复原值、applier 还原、trampoline **保留可执行**（不擦 0xFF，`osdrel=0`）；O4 槽位被别人写过时
install 一个字节都不写。

## 构建链与自洽性

`v4-edits.patch`（43 个 hunk / 5 个文件）是唯一的“差异来源”，`check_navv4.py` 用严格上下文
（无 fuzz）把每个文件重建后与 navv4 源码逐字节比较，并断言每个文件的 hunk 数：

```
navv3/navanav.c    --(27)--> navv4/navanav.c
navv3/ui.c         --( 6)--> navv4/ui.c
navv3/ui.h         --( 2)--> navv4/ui.h
navlib/nav_pages.c --( 5)--> navv4/nav_pages_v4.c
navlib/nav_pages.h --( 3)--> navv4/nav_pages_v4.h
```

`nav_store_v4.c` 不是复制：它 `#include "../navlib/nav_store.c"`，checker 固定该文件 sha256 并禁止
第二个 `nav_store_save()`/`build()` 实现。`stubv.S` 的 B.W 尾字节按最终地址 `0x03E9F0C8+0x12 →
0x0407F9AE` 写死（汇编器不知道链接地址），checker 用独立编码器复核 `e0 f1 68 bc`。

## 构建步骤（`build_navv4.sh`）

1. 受保护 BIN sha256 + 476 文件清单校验（前后各一次）
2. 汇编 swap stub（48 B）和 visibility trampoline（28 B，链接在 0x03E9F0C8）
3. 编译上游 `gfx.c/assets.c`（哈希不变）、平台层、i18n、`ui.c`、`navanav.c`、
   `nav_pages_v4.c`、`nav_store_v4.c`、`osd_off.c`、两个 blob
4. 链接 0x00A13000，GXLD 尺寸校验，第二次独立链接要求逐字节相同
5. `check_navv4.py`：329 条静态检查（ABI、可加载性、page/EDIT/OSDOFF 接口、地址政策、
   Thumb 位、red line、栈预算、卡片契约、CJK、provenance）
6. 重新生成 `NOVALANG.BIN`（`port/gx9/cjk/mklang.py`，49,584 B，16 KB 余量）
7. `test_navv4_edit.py` 406 条 + `test_navv4_store.py` 38 条 + `test_navv4_pages.py` 263 条 +
   `test_navv4_osdoff.py` 43 条 + `test_navv4_hooksafe.py` 57 条（P0-1/P0-2/P0-3 的专项契约）
8. novahold 三个验收套件（KEYADDR=0）128 条回归；`test_navv4_novahold_regression.py` 复用
   `novanav/test_novanav_regression.py` 的 KEYADDR=0 机制，只把“REFUSE 后 trampoline 擦成 0xFF”
   这一条被 P0-1 取代的断言换成“trampoline 仍可执行 + 旧 B.W 跳进来是 pass-through”
9. 复制到 `out/GX9LDR_NAVV4.BIN`，写 `out/build-info.txt`

合计 **1,264 条断言**（329 静态 + 406 + 38 + 263 + 43 + 57 + 128）。

## 真机前注意

- OSDOFF 的 `+0x1CC` bit0 硬件语义仍有报告 §5.4 的 B+ 级不确定性：真机先开 30 秒观察网格消失
  且我们的画面在；若画面变黑立即关机（说明假设错），上报后回退 `OSDOFF=0`。
- navv4 尚未真机验证；建议先以 `OSDOFF=0` 跑一遍 v3 的已验证动线（翻页/改值/强调色/退出），
  再单独开 `OSDOFF=1` 验证网格。
- 语言包必须使用本次生成的 `navv4/out/NOVALANG.BIN`（49,584 B）；旧包没有新增页面的译文。
