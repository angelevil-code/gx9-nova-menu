# GX9 第一个可见 mod：菜单解锁载荷（RAM-only）

> 2026-12-06 · B 分支（自建最小可用 mod） · 只改 RAM，断电即恢复，不写相机闪存
> 产物：`port/gx9/payload_unlock.c`、`port/gx9/test_unlock.py`、`out/GX9LDR_UNLOCK.BIN`（1505 B）、本文件
> 未改 `repo/`、未改 `build/gx9/tree`、未改任何已有文件。

---

## 0. 一页纸

| 项 | 结论 |
|---|---|
| **改哪一条** | `[i.Resolution]` 值列表的第 0 项（值码 `0x0003`，第 1 页 0x29 行的子表 `0x05EB31B0`），`state: 1 hidden → 4 enabled` |
| **改哪个字节** | `0x05EB31B2`：`0x01 → 0x04`（只 1 字节） |
| **附带探针（预期看不到）** | `[Quality]` 的 `3D FINE/3D STD.` 两项（`0x05EB1132`、`0x05EB113A` 同样 `1→4`）——用于实测"菜单刷新会不会刷回"，是本轮模型的自检 |
| **依据强度** | 字段语义 **高**（GX80 natmenu 模型 + GX9 实机 live 差分双向印证）；"不会被刷回" **中高**（2260 个写状态调用点全扫描，0 个指向该表；仍有"泛型写手"未覆盖的残余风险）；"看得见" **中**（值码 3 在 GX80 模型里没有文案 `label_sid=0xffff`，可能画成空行） |
| **怎么判断可见** | 开机后 `MENU → [i.Resolution]`：正常 4 项（HIGH/STANDARD/LOW/OFF），改后 5 项（多出的一项在最上面）。卡片根目录同时出现 `a:\GX9UNLOCK.LOG` |
| **回滚** | 断电即可（只改 RAM）。想彻底撤掉：删掉卡上的 `GX9LDR.BIN` |
| **载荷大小** | 1505 B（上限 1 MiB），8 字节 `GXLD`+4×0 头，代码从 `0x00A13008` 起 |
| **离线验证** | `python port/gx9/test_unlock.py` → **56 条断言全过**；用 unicorn **执行真二进制**，不是 Python 重写逻辑 |

---

## 1. 先把菜单页表从 dump 里解出来

### 1.1 dump 本身

`out/ramdump/GX9RAM.BIN`：16 B 头 + 13 个 `{addr,len,data}` 块，逐字节闭合（`16+13*8+442368 = 442488`）。
菜单活表在块 `0x05EB0000`（320 KiB）。记录结构（与 `build/gx9/src/natmenu.c` 的 `nm_rowsig` 完全一致）：

```
{ u16 id; u8 state; u8 type; u32 sub; }      // state 在记录 +2，type 在 +3，sub 在 +4
```

### 1.2 两张已锚定页表（`reports/ramdump-analysis.md` §2.2/§4.1）

| 页 | GX9 基址 | 行数 | 终止符 | 与 GX80 页的 item 重合 |
|---|---|---:|---|---|
| 页 0（拍照菜单） | `0x05EB08E0` | 32 | `0x05EB09E0` = `0x0000FFFF` | 28/38，J=0.667 |
| 页 9（录像菜单） | `0x05EB23C0` | 22 | `0x05EB2470` | 20/24，J=0.769 |

这两张页表**全表只有 1 个 state≠4 的行**：id `0x0007`（Stabilizer），state=2（greyed）——
分别在 `0x05EB0970` 与 `0x05EB2428`。**但它们不是本轮的目标**，原因见 §3。

### 1.3 页 0 中 item 0x29 的取值子表

页 0 第 11 行 `0x05EB0930`：`{id=0x0029, state=4, type=1, sub=0x05EB31B0}`。
`0x05EB31B0` 起 5 条 + 终止符：

| 地址 | id | state | type | sub |
|---|---:|---:|---:|---:|
| `0x05EB31B0` | `0x0003` | **1** | 1 | 0 |
| `0x05EB31B8` | `0x0006` | 4 | 1 | 0 |
| `0x05EB31C0` | `0x0005` | 4 | 1 | 0 |
| `0x05EB31C8` | `0x0004` | 4 | 1 | 0 |
| `0x05EB31D0` | `0x0000` | 4 | 1 | 0 |
| `0x05EB31D8` | `0xFFFF` | 0 | 0 | — 终止符 |

**这是哪一项？** `build/gx9/src/natmenu_table.inc`：`{0x029, ..., "M:0x029 i.Resolution"}`，值表 `val_first=137, count=6`，
GX80 值集 = `{0x3, 0x6, 0x5, 0x4, 0x7, 0x0}`（顺序相同）。
GX9 的这张表 = `{3, 6, 5, 4, 0}` —— **5/6 与 GX80 同序重合**（GX9 少了 `7 EXTENDED`），
且 `0x6/0x5/0x4/0x0` 正是 `HIGH/STANDARD/LOW/OFF`（`nm_values[137..142]`）。
⇒ 这是 **i.Resolution**，隐藏项是值码 `0x0003`。

**值码 3 是什么？** 不知道，而且不猜：它在 GX80 的模型里 `label_sid = 0xffff`（无文案），说明固件本来就没给它文字。
本轮只动 **state 字段**（语义有据），不动 id、不给它编名字。

---

## 2. state / type 的语义与依据

`build/gx9/src/natmenu.h:20`（GX80 v1.2 固件 `MenuRefreshStates 0x2152CC` 的行为模型）：

```
/* native row state byte (MenuRefreshStates 0x2152cc):
   0 removed, 1 hidden, 2 greyed, 3 drawn, 4 enabled, 5 drawn/no cursor */
enum { NM_ST_REMOVED=0, NM_ST_HIDDEN=1, NM_ST_GREY=2, NM_ST_SHOWN=3, NM_ST_ENABLED=4, NM_ST_NOCURSOR=5 };
```

- "可用"判定是 **state == 4**：`natmenu.c:265-267` 写明固件 `0x216288` 的 enabled test 是 `state == 4`，`b3` 曾接受 3 会绕过规则。
- `type` 只见到两种取值：页表/子表里的"行"=1，子表里被引用的数据行=0；本轮**不动 type**（没有可靠语义）。
- GX9 侧对应：`out/gx9_port/gx9_addrmap_final.tsv:126` `0x002152cc → 0x0021534c → 0x0413E53A`（codetail high），
  反编译 `out/ghidra/gx9_b3e8/0413e53a.c` 是一个 ~250 个 per-feature 更新函数的总刷新器；
  写状态的原语是 `0413cace.c`（按 **id** 在表里找行、只写 `+2`）、`0413cb08.c`（把整表 **批量重置** 成某个值）、
  `0413cb86.c`（条件批量）。
- **实机时间序列**（`out/ram_snap/menu_run/`，46 帧，只读采样）证明这套语义在真机上成立：
  `0x05EB0970` 与 `0x05EB2428`（Stabilizer 行）在菜单打开时 `2 → 4`；
  `0x05EB2460`（id 0x22）`4 → 1`。即：**开菜单会整体重算 state**。

---

## 3. 为什么不是最显眼的两个目标（关键发现）

### 3.1 Stabilizer 行 `2 → 4`：会被刷回

- 写它的是 `FUN_04133478` → `FUN_0413CACE(7, uVar3, 页表)`，`uVar3 ∈ {2,4}`。
- 实机 live 序列（`out/ram_snap/menu_run/s0011→s0012`）：两行都在用户进菜单的同一刻 `2 → 4`。
- 结论：**开机改它，进菜单就被重算覆盖**；而且相机会自己算成 4（本机有镜头防抖），改了也看不出差别。**不选。**

### 3.2 Quality 的 `3D FINE / 3D STD.`：每次开菜单被"先全隐藏"

- 写它的是 `FUN_041358D4`（`out/ghidra/gx9_b3e8/041358d4.c`），开头就是
  `FUN_0413CB08(1, 0x05EB1108)` = **把整张表重置成 1(hidden)**，随后只把 id `0/1/4/5/3` 打开。
- 所以 6/7 两项在**每次菜单刷新**都会被打回 1。**保留为探针**（见 §4.3），不作为主效果。

> 这两条不是"猜"，是反编译 + 真机时间序列两头对上的结论。原始任务里"把某条 state 从 X 改成 Y"这个做法，
> 对**动态条目**在 GX9 上不成立——这是本轮最重要的负面结论。

---

## 4. 选中的目标与"不会被刷回"的依据

### 4.1 只有这一条是静态隐藏

在两张锚定页表的所有子表里，state=1 的条目一共 6 个，落在 3 个 item 上：
`0x03 Quality`（id 6,7，被 §3.2 批量重置）、`0x07 Stabilizer`（值 0，被 §3.1 更新函数写）、
**`0x29 i.Resolution`（值 3）——没有任何更新函数写它**。

### 4.2 全量写手扫描（可复算）

对 `out/ghidra/gx9_b3e8/` 的 **397 个已反编译函数**里所有
`FUN_0413CACE / CB08 / CB86` 调用点做解析（共 **2260 处**，把 `DAT_xxxx` 字面量解析成绝对地址）：

- 解析不出表地址的 101 处全部是带参泛型（表由调用者传入）；刷新器 `0x0413E53A` 的调用表里不含这些函数；
- **指到表 `0x05EB31B0` 的写调用：0 处**；
- 镜像里 6 处 `0x05EB31B0` 字面量逐一定位：2 处在代码池（`0x042918AC`、`0x042A5588`），只被"取列表指针"（`FUN_04291728`）
  和"画/格式化"（`FUN_042a515c` 的 `FUN_0414db9c`）读取，**不写 state**；其余 4 处在数据/池区。
- 字面量 `0x05EB31B2`（state 字节地址本身）在固件镜像里 **0 次出现**。

⇒ 这条 state **没有写手**，开机写入后不会被菜单刷新改回。这是本轮唯一站得住的"持久可见"目标。

### 4.3 载荷做的三件事（全部是 state 字节）

| # | 记录 | 字节 | 旧 → 新 | 角色 |
|---|---|---|---|---|
| A | `0x05EB31B0` i.Resolution 值 3 | `0x05EB31B2` | `01 → 04` | **主效果**（持久） |
| B1 | `0x05EB1130` Quality 值 6 = 3D FINE | `0x05EB1132` | `01 → 04` | 探针（预期被 `CB08(1,…)` 刷回） |
| B2 | `0x05EB1138` Quality 值 7 = 3D STD. | `0x05EB113A` | `01 → 04` | 探针（同上） |

写 B 的理由：如果真机上 3D 两项**出现了**，说明我们对刷新路径的理解是错的（那 A 更稳）；如果没出现，与模型一致，
日志里仍然留有"写成功"的证据。B 不会破坏任何东西（最坏就是被刷回原值）。

---

## 5. 载荷设计（`port/gx9/payload_unlock.c`）

- **白名单**：`allowed_entry()` 只认 `0x05EB31B0`、`0x05EB1130`、`0x05EB1138` 三条记录；任何别的地址 → 拒绝。
- **写前全量校验**（任何一条不符 → 一个字节都不写）：
  1. 逐条：id 必须等于期望、state 必须仍为 `1`、type 必为 `1`、`+4` 必为 0；
  2. 邻居/终止符：i.Resolution 的 4 个邻居 + 终止符、Quality 的 7 个邻居 + 终止符，逐 32 位比对；
  3. 父行：`0x05EB0930` 必须是 `{id=0x29,state=4,type=1,sub=0x05EB31B0}`，
     `0x05EB08F0` 必须是 `{id=0x03,state=4,type=1,sub=0x05EB1108}`。
- **日志先行**：先 `fs_open("a:\\GX9UNLOCK.LOG")` 写 `PRE`/`PARENT` 行，再写 RAM，再写 `WRITE`/`RESULT` 行，最后 close。
  **打不开日志就不改 RAM**（没证据就不动）。
- **写后回读**：每写一字节立刻回读，不等于 4 记 `BAD`。
- **安全失败**：所有路径 `return 0`；不碰闪存 API（只调 `fs_open/write/close`，`fs_read` 都不调）。
- 日志样例（离线跑出来的原文）：

```
GX9 UNLOCK v1 (RAM only)
PRE 05eb31b0 id=0003 state=01 type=01
PRE 05eb1130 id=0006 state=01 type=01
PRE 05eb1138 id=0007 state=01 type=01
PARENT 05eb0930=01040029 sub=05eb31b0
PARENT 05eb08f0=01040003 sub=05eb1108
WRITE 05eb31b2 01->04
WRITE 05eb1132 01->04
WRITE 05eb113a 01->04
RESULT OK 03/03 fail=00000000
```

失败时最后一行是 `RESULT REJECT fail=xxxxxxxx`，fail 位：

| 位 | 含义 |
|---|---|
| `0x01` | A 记录本身不符（id/state/type/sub） |
| `0x02` | i.Resolution 邻居或终止符不符 |
| `0x04` | Quality 邻居或终止符不符 |
| `0x08` | i.Resolution 父行（0x05EB0930）不符 |
| `0x10` / `0x20` | 3D FINE / 3D STD. 记录本身不符 |
| `0x40` | Quality 父行（0x05EB08F0）不符 |
| `0x80` | 写后回读失败 |

---

## 6. 构建（可复现）

```bash
cd nova-gx9 && . tools/env.sh
clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft \
      -O1 -fno-inline -ffreestanding -fno-builtin -nostdlib -fno-pic -mno-unaligned-access \
      -c port/gx9/payload_unlock.c -o /tmp/unlock.o
# 链接脚本（临时，不入库）：.hdr 在 0x00A13000（8 B），代码从 0x00A13008
ld.lld -T /tmp/unlock.ld --entry=entry /tmp/unlock.o -o /tmp/unlock.elf
llvm-objcopy -O binary /tmp/unlock.elf out/GX9LDR_UNLOCK.BIN
```

- 产物 1505 B，前 8 字节 `47 58 4c 44 00 00 00 00`（`GXLD`+4×0），`entry` 在 `0x00A13008`（Thumb）。
- **`-fno-inline` 不是随手加的**：见 §10 的工具链 bug。

---

## 7. 离线验证（`port/gx9/test_unlock.py`）

不是 Python 重写逻辑，而是 **unicorn 直接执行 `out/GX9LDR_UNLOCK.BIN`**：把 13 个 dump 块灌进模拟内存，
stub 掉 `fs_open/write/close`（记录写出的文件内容），r0=loader_status，从 `0x00A13008|1` 跑，SP/栈照给。

`python port/gx9/test_unlock.py` → **OK: 56 assertions passed**，覆盖：

1. **happy path**：只有 `0x05EB31B2/0x05EB1132/0x05EB113A` 三个字节变化，均 `01→04`；13 个 dump 块其余字节**逐字节不变**；
2. **日志**：`PRE` 三条原值、`PARENT` 两条父行、`WRITE` 三条回读、`RESULT OK 03/03`；
3. **拒绝路径**（每条都断言"零写入"+ 正确 fail 位）：state 已是 4、id 被改、邻居被改、终止符被改、父行被改（两个）、Quality 邻居被改；
4. **打不开日志** → 零写入、零日志；
5. **二进制卫生**：`GXLD` 头、≤1 MiB、代码在 +8；用 capstone 解 `movw/movt`，断言载荷里**没有**任何 `fs_*` 之外的固件代码地址（即不可能调闪存 API）。

---

## 8. 真机验证步骤（只换卡上一个文件，不刷机）

1. 把 `out/GX9LDR_UNLOCK.BIN` 复制到 SD 卡**根目录**，改名 **`GX9LDR.BIN`**（全大写，FAT32）。
2. 卡插回相机，正常开机（不用进 service 模式）。
3. 开机完成后把卡取出插电脑，确认根目录有 **`GX9UNLOCK.LOG`**，内容应为 §5 的 `RESULT OK 03/03`。
4. 插回卡，按 `MENU` → 第 1 页（拍照页）→ 选 **[i.Resolution]**：
   - 改前：4 项（HIGH / STANDARD / LOW / OFF）；
   - 改后：**5 项**，多出来的一项在列表**最上面**（值码 3，可能没有文字，只有一行空/图标）。
5. 再看 [Quality]：`3D FINE / 3D STD.` **预期不出现**（§3.2 的批量重置）。若出现了，见 §11。
6. 结束：关机 → 断电即恢复；想彻底停用就删掉卡上的 `GX9LDR.BIN`。

> 不要选那两个 3D 项（如果真出现了）：GX9 没有 3D 镜头，选中可能把画质写成相机不支持的值。
> i.Resolution 的值码 3 同理，只"看"不"选"。

---

## 9. 看不见时怎么排查

| 现象 | 含义 / 下一步 |
|---|---|
| 卡上没有 `GX9UNLOCK.LOG` | 载荷没跑或被拒在打开日志之前。检查：文件名是否正好 `GX9LDR.BIN`、大小 ≤1 MiB、前 4 字节 `GXLD`、卡是 FAT32、loader 是否还在（之前 `GX9OK.TXT` 那套能不能跑） |
| 日志最后 `RESULT REJECT fail=…` | 按 §5 的位表定位：多半是相机固件版本/模式与 dump 不一致（id、邻居或父行变了）→ 重新 dump 后重算常量 |
| `RESULT OK` 但 [i.Resolution] 没变化 | ① 清单本来只有 4 项就是没画出来——值码 3 无文案，UI 可能直接跳过无 label 的行；② 另有一条我们没覆盖的写手把 state 改回去了（见 §10 第 2 条）；③ 当前菜单页不是页 0（换个拍摄模式再看） |
| [Quality] 里 3D 两项出现了 | 说明"开菜单批量重置"这条在真机上不成立（我们的刷新模型有偏差），此时 A 同样应该可见；把 `0x05EB1138` 附近 dump 回来对一下 |
| 菜单/相机行为异常 | 立即关机（RAM 清空即恢复）。不要连续开机复现，先把 `a:\GX9UNLOCK.LOG` 取下来 |

进阶定位（下一轮 10 分钟）：用现成的只读采样流程 `python port/gx9/ram_watch.py --watch out/ram_snap/live --seconds 170`，
但把块表改成 `0x05EB1000/0x05EB1100`，开机后**先别进菜单**采一帧、进菜单后再采一帧——直接看
`0x05EB31B2` 在进菜单前后有没有被改回 1。这一步能把"刷新有没有碰它"钉死。

---

## 10. 边界、未验证的假设、以及一个工具链 bug

**没验证的假设（诚实清单）**

1. **画不画**：`state=4` 只说明"可用"，具体绘制路径没有反编译；值码 3 无文案，UI 可能画成空行、也可能跳过。
2. **写手扫描的边界**：2260 个调用点来自 Ghidra 自动切分的 397 个函数；101 处"表地址由参数传入"的泛型写手没有逐条追调用者。
   已确认刷新器 `0x0413E53A` 不调用它们，但别的入口（例如某个设置页）理论上可能。
3. **表会不会被整体重建**：实机 46 帧里 id/sub 从未变过（只有 state 变），所以"结构是静态的"有实测支持；但没有覆盖所有模式切换。
4. **栈**：载荷用 128 B 栈（`push` + `sub sp,#0x80`），与已有 `payload_ramdump` 同一量级；loader 的栈容量未单独验证。
5. **cache**：只做数据写、同核后续读取，未做 cache 维护（与 `payload_ramdump` 读一致性同一假设）。

**工具链 bug（会影响后续所有载荷，务必记住）**

`tools/llvm` 的 clang 23.1.7（llvm-mingw）在 `--target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -O1/-Os/-O2` 下，
把最经典的字符串拷贝

```c
while (*s) *p++ = *s;
```

**编译成一个死循环**：`strb r2,[r0],#1; b .-4`（p 后自增有，s 的后自增丢了），只反复写第一个字符。
内联版和独立函数版都中招。本载荷最初的 1505 B 版本就是这样被 unicorn 测试抓出来的。
规避：① `put_s` 改成显式下标写法（本文件已改）；② 编译加 `-fno-inline`；
③ **任何新载荷都要先用 unicorn 跑一遍真二进制**，别信"编译过了就是对的"。

---

## 11. 下一步（若本条在真机上不可见）

1. 先做 §9 的"进菜单前后两帧"定位：确认 `0x05EB31B2` 是否被刷。
2. 若被刷：改成"把父行 `0x05EB0930` 的 sub 指向一份我们自己的副本"（`sub` 字段不在刷新的写入范围内；
   需要先在 0x05EB0000 块里找一段确认空闲的 RAM 放 64 B 副本）——这条路线能同时保住 `3D FINE/3D STD.` 的文案。
3. 若没被刷但仍不显示：说明绘制层跳过无 label 的值；改用"把隐藏项 id 改成 `0x0007`（GX80 文案 EXTENDED）"的变体，
   代价是要先确认 GX9 的值表里有 7 的文案（可用 `nm_string(0x09c0)` 的 GX9 实现读一次）。
4. 真要做"改状态就能持久"的通用能力，只剩**在 RAM 里改刷新器代码**一条路（`FUN_041358D4` 的批量重置常量 1→4 之类），
   但那超出"只改已确认字段"的铁律，需要单独评审。

---

## 12. 证据索引

| 结论 | 证据 |
|---|---|
| 记录结构、state/type 语义 | `build/gx9/src/natmenu.c:55-79`、`natmenu.h:20,31,105`、`natmenu.c:265-267` |
| 页 0 / 页 9 锚定 | `reports/ramdump-analysis.md` §2.2、§4.1（`0x5EB08E0`/`0x5EB23C0`） |
| item 0x29 = i.Resolution、值集 | `build/gx9/src/natmenu_table.inc`（`M:0x029`、`nm_values[137..142]`）+ dump `0x05EB31B0` |
| GX9 刷新器映射 | `out/gx9_port/gx9_addrmap_final.tsv:126`（`0x002152cc → 0x0413E53A` high） |
| 状态写原语与批量重置 | `out/ghidra/gx9_b3e8/0413cace.c`、`0413cb08.c`、`0413cb86.c`、`041358d4.c`、`04133478.c` |
| 刷新在"进屏幕"时触发 | `out/ghidra/gx9_b3e8/0413eabe.c`、`0413f428.c`（7 个 caller） |
| 实机 state 会变 | `out/ram_snap/menu_run/s0011→s0012`（`0x5EB0970/0x5EB2428`: 2→4；`0x5EB2460`: 4→1） |
| 目标表无写手 | 本报告 §4.2（2260 个调用点全扫描，可复算） |
| 载荷行为 | `port/gx9/payload_unlock.c`、`port/gx9/test_unlock.py`（unicorn 执行真二进制，56 断言） |
