# nav-store：NOVA 菜单设置的持久化模块

> 生成：2026-12-08 · 角色：`nav-save`（交付给 lead 集成）
> 交付物：`port/gx9/navlib/nav_store.h` / `nav_store.c` / `test_nav_store.c` / `build_nav_store.sh`
> 一行复现：`sh port/gx9/navlib/build_nav_store.sh`（6 道门禁 + 69 条断言，退出码 0）
> 标注：`[O]` 实测、`[D]` 推导。相机离线，本文所有证据都是主机（真文件 + 真编译器）证据。

---

## 0. 一页纸

| 项 | 值 |
|---|---|
| 模块大小 | **C 300 行 / 头 87 行**；ARM 目标 `.text 1,992 B`、`.bss 2,077 B`、`.data 0` `[O]` |
| 主机测试 | `test_nav_store.c` 516 行，**69 条断言全过**，跑 10 组场景 + 200 个随机文件 `[O]` |
| 存储 | `a:\NOVAUI.CFG`（8.3），`KEY=VALUE` 每行一个、`#` 注释；新增 4 个键 |
| 写卡方式 | **读旧文件 → 只替换我们那 4 行 → 整体写回 → 读回逐字节比对**；绝不截断写半个文件 |
| 失败语义 | 读不到/超 1 KiB/写失败/读回不符 → `save` 返回 **-1**、**一个字节都不写**、内存值不变、`dirty` 仍为 1 |
| 无 libc | 目标准确性由 `llvm-nm -u` 断言：未定义符号**只有** `p_fclose/p_file_write/p_fopen/p_fread` `[O]` |
| 链接证据 | 与真 `port/gx9/novanav/plat_gx9.c` 一起 `--no-undefined` 链接通过 `[O]` |
| 内存安全 | 同一套断言在 **ASan + UBSan** 下再跑一遍，0 报告 `[O]` |
| 可复现 | 连跑两次，整份日志 `diff` 为空、卡文件 sha256 相同 `[O]` |
| 未改动 | 只写了 `port/gx9/navlib/` 与本报告；`CURRENT.md`(12-07 09:25)、`_todo.json`(12-07 13:55)、`novanav/`(23:55)、`novahold/`(12-06)、`out/`(14:10) 的时间戳全部早于本轮开工时间，一个字节都没动 |

---

## 1. 接口（严格按约定签名）

```c
/* 4 个设置项：0 语言(0..19) 1 菜单样式(0..1) 2 S9辅助线(0..1) 3 强调色(0..3) */
void nav_store_load(void);                     /* 从卡上读，缺省安全 */
unsigned nav_store_get(unsigned idx);          /* 当前值 */
void nav_store_set(unsigned idx, unsigned v);  /* 改值（内存） */
int  nav_store_dirty(void);                    /* 有未保存改动 */
int  nav_store_save(void);                     /* 返回 0 成功；失败不改内存 */
```

语义补充（头文件里逐条写了）：

| 函数 | 细节 |
|---|---|
| `load` | 可重复调用；**调用前就已经是默认值**（4 个入口都带惰性初始化），所以「忘了 load」不会读到 0 |
| `get` | `idx >= 4` → 返回 0，不越界读 |
| `set` | **越界不钳位、直接忽略**（表在模块里，菜单用 `nav_store_max(i)` 回绕就不会踩到）；值改回原值 `dirty` 自动回 0 |
| `dirty` | 是「内存 ≠ 卡上」的比较，不是粘性标志；`load`/成功 `save` 都清零 |
| `save` | 无改动时也会写（内容幂等，字节完全一致），所以调用方不需要先判断 |

另加两个 `static inline` 便利函数（**不改变上面 5 个签名**）：`nav_store_max(i)`、`nav_store_def(i)`；
以及 `extern volatile unsigned nav_store_stats[5]`（`{加载, 加载失败, 保存, 保存失败, 写入字节}`，给卡上日志用）。

---

## 2. 文件格式（与现有 CFG 兼容）

`a:\NOVAUI.CFG`，和 `port/gx9/nova_ui/i18n_pack.c` 读 `LANG=xx` 的那个文件是**同一个**：

```
# 一行一个 KEY=VALUE；'#' 开头是注释；不认识的键原样保留
LANG=zh                ← 别的模块的键，我们不碰
THEME=2                ← 将来别的模块的键，我们不碰
LANG_IDX=3             ← 我们的：0..19，默认 0
MENU_STYLE=0           ← 我们的：0..1，默认 0
S9_GUIDE=1             ← 我们的：0..1，默认 1
ACCENT=2               ← 我们的：0..3，默认 0
```

解析规则（都写进实现注释）：

- 键名 **整键比较、ASCII 大小写不敏感、不做前缀匹配** —— `LANG` 与 `LANG_IDX` 永远不相等，这是 `LANG=zh` 活下来的根本原因；
- 值前后允许空格/制表符，行尾允许 `\r`（CRLF 文件照样读）；
- 值必须是纯十进制：空值、负数、`abc`、`3.5`、超过 5 位 → 该项**回默认**（不会整文件作废）；
- 同一个键出现两次：**第一次决定值**，`save` 时合并成一行；
- 别的行（注释、空行、`LANG=zh`、`lutbase.NAME=1`、甚至二进制乱码）**逐字节原样写回**；
  我们无法区分「别人的键」和「坏行」，而删掉看不懂的东西是这个模块唯一不能做的事；
- 我们自己那 4 行重写后是规范形式（`NAME=VALUE\n`），所以连续两次 `save` 字节相同。

---

## 3. 为什么不会丢掉 `LANG=zh`

`p_file_write()` 是 mode 1，**会截断**（PAYLOAD-RULES 第 8 条，真机实测）。所以 `save` 的流程是：

```
1) p_fopen/p_fread/p_fclose 读旧文件   （≤ 1 KiB，读满还要探一个字节判断是否超长）
2) 逐行扫描：不是我们的键 → 原样拷进新缓冲；是我们的键 → 写规范行（第一次出现的位置，重复的丢掉）
3) 文件里没有的键 → 按 0..3 顺序追加
4) 一次 p_file_write 写整份新内容
5) 再读回、逐字节比对 —— 一致才算成功
```

**任何一步装不进 1 KiB，就地返回 -1，一个字节都不写。** 具体拒绝的三类（都有断言）：

| 情况 | 行为 |
|---|---|
| 文件 > 1024 B | `load` 用默认值；`save` 返回 -1，**文件原封不动** |
| 文件 1023 B（能读满、但改写会撑破缓冲） | 同上 |
| 读错误（固件返回 `0x8000xxxx`） | 同上 —— 读不可信的文件不重写 |

不这么做的话，一张卡上有 `LANG=zh` 的用户升级后会突然变英文，而且没人知道为什么。

---

## 4. 测试证据

`sh port/gx9/navlib/build_nav_store.sh` 一次跑 6 道门禁 `[O]`：

```
[1/6] 源码门禁：nav_store.c 无 libc / 无动态内存（**先用金丝雀证明这道门禁不是空转**）
[2/6] 主机编译：nav_store.c + test_nav_store.c → out/test_nav_store.exe
[3/6] 主机断言：69 assertions, 0 failed
[4/6] ARM freestanding 编译 ×2（plat.h 与 plat_gx9.h 各一次）+ 未定义符号审计
[5/6] 与真 plat_gx9.c 一起 --no-undefined 链接通过（2,494 B text）
[6/6] ASan + UBSan 重跑同一套断言：干净
```

### 4.1 十组场景（每条都是对**盘上字节**的断言）

| 组 | 场景 | 关键断言 |
|---|---|---|
| T1 | 空卡（文件不存在） | 默认 0/0/1/0；`save` 后文件**恰好**是四行 `LANG_IDX=0\nMENU_STYLE=0\nS9_GUIDE=1\nACCENT=0\n`；`dirty` 清 0；重载读回 |
| T2 | 已有 `LANG=zh` + UTF-8 注释 + 空行 + `THEME=2` | 这四行**逐字节原样保留**；整份文件等于「旧行 + 我们四行」；`ACCENT=2` 在原位置被保留 |
| T3 | 值越界 `LANG_IDX=99` / `ACCENT=9` | 这两项回默认；**同一文件里的 `MENU_STYLE=1` 仍然生效**（逐键 fail-closed，不是整文件作废）；`save` 把两行就地修好 |
| T4 | 截断 / 二进制乱码 / 2 KiB / 1023 B | 都不崩；能读的键照用；超长文件 `save` 拒绝且**文件长度不变** |
| T5 | 连续两次 `save` | 两次内容**字节相同**（幂等） |
| T6 | get/set/dirty/范围 | 越界值忽略不钳位、越界下标忽略、`get(99)` 返回 0、改回原值 `dirty` 回 0 |
| T7 | 保存失败（写错误 / 卡"骗"成功但少写 1 B） | 返回 -1、内存值不变、`dirty` 仍 1、**卡上文件不变**；恢复后重试成功 |
| T8 | 卡契约 | 每次调用路径**恰好** `a:\NOVAUI.CFG`；8.3 合法；`load` 只开 1 次、`save` 开 2 次（旧文件 + 读回） |
| T9 | 200 个固定种子随机文件 | 不崩、值永远在范围内、`save` 只可能答 0 或 -1、**成功保存后一定读回同样的值** |
| T10 | 集成形状演示 | `LANG=zh` 留着、改两项、文件依旧人类可读（见下） |

T10 结束时盘上的文件（构建日志原样）：

```
LANG=zh
# NOVA UI settings: the four keys below are written by nav_store.c
LANG_IDX=3
MENU_STYLE=0
S9_GUIDE=1
ACCENT=2
```

### 4.2 为什么这些证据够

| 关心的事 | 证据 |
|---|---|
| 不会丢别的键 | T2 整文件字节相等；`save` 的实现里唯一的写操作是「整份重写」 |
| 不会崩 | T4/T9 + ASan/UBSan 全套 0 报告；所有循环上界写死（见 §5.4） |
| 失败不脏内存 | T7 三条：值、`dirty`、盘上文件 |
| 会跑在载荷里 | `-ffreestanding -nostdlib` 编译通过，未定义符号只有四个 `p_*`；与真 `plat_gx9.c` 链接通过 |
| 可复现 | 两次运行日志 `diff` 为空；卡文件 sha256 `8af7fdb4…` |

---

## 5. 我集成时要注意什么

### 5.1 加进载荷只要两行

`platform/` 不用动：`nav_store.c` 只 `#include "plat.h"`（就是 `plat_gx9.h` 第 35 行再导出的那份契约），
你现有的 `$CF` 里已经有 `-I../../../repo/developer/src`，**不需要任何新编译开关**。

```sh
clang $CF -c ../navlib/nav_store.c -o "$OUT/nav_store.o"      # 第 1 行
ld.lld -T novanav.ld --entry=entry --no-undefined --gc-sections ... "$OUT/nav_store.o"   # 第 2 行：加进链接
```

菜单源码 `#include "nav_store.h"` 时要给编译器加一个 `-I../navlib`（头文件和 .c 同目录，.c 自己不用加）。
如果你更想让 .c 显式包含载荷的平台头，编译时加 `-DNAV_STORE_PLAT_GX9=1`（门禁 [4/6] 已经各测了一遍，两条路都能编）。
`--gc-sections` 会在，所以菜单没调到的函数不会进载荷。

### 5.2 什么时候调 `save` —— 由你决定，但上游有现成规矩

模块**不做任何时机判断**。`repo/developer/src/feat.c:1121-1129` 是同一块卡上的既有规矩，照抄即可：

- 菜单打开时**不写卡**（b26：菜单开着写卡会冻住菜单），**菜单关闭那一刻立刻写**；
- 录制中不写；半按/全按快门后 **4 s 内**不写；只在拍摄界面写；
- 不要从按键钩子/中断里调（`save` 会开流、写盘，最多两轮文件 I/O）。

注意：`p_recording()` 在 GX9 上**没有映射**（`plat_gx9.h` 的 NOT PORTED 列表），调用它只会链接失败或返回 -1，
所以「录制中不写」这条在载荷里做不到 —— 实际可执行的就一条：**菜单关闭、按键松开之后，在 NOVA 的任务里调一次**。
`if (nav_store_dirty()) nav_store_save();` 是推荐写法（没改过就不写卡）。

### 5.3 三个必须知道的实现细节

1. **不可重入**：两个 1 KiB 缓冲是 `static`（故意的：一次 `save` 不该吃掉载荷的栈预算）。
   只从一个任务（NOVA 的 UI/菜单任务）调；**不要并发调**。
2. **`p_fopen` 是全局单流**（`plat_gx9.c:65`：已有流会先被 `fs_close`）。我们的 `load`/`save` 是「开-读-关」一气呵成、
   中间不回调任何别的模块，所以安全；但**不要在别的模块持有 p_fopen 流的时候进来**。
   现有代码里 `i18n_pack.c` 用的是 `p_file_read`（无全局流），不冲突。
3. **越界值不会自动修复**：`ACCENT=9` 读成默认 0 后 `dirty` 是 0，所以用户不动设置就不会写卡；
   一旦用户改了任何一项，`save` 会顺带把那行修成规范值。这是有意的（避免每次开机都写一次卡）。

### 5.4 有界性（PAYLOAD-RULES）

| 循环 | 上界 |
|---|---|
| 读文件 | 最多 8 次 `p_fread` + 1 次探针；缓冲 1024 B |
| 行扫描 | `i` 每轮至少前进 1 字节，且 `i < n ≤ 1024`；另加 `guard < NAV_BUF` |
| 键长度 | 最多看 16 字节，超了就判「不是我们的键」 |
| 值解析 | 最多 5 位数字 |
| 写回 | 每次追加前先查剩余空间，装不下立即返回 -1 |
| 表 | 固定 4 项，全部 `for (k = 0; k < NAV_STORE_N; k++)` |

另外：实现里没有 `while (*s) *p++ = *s++` 这类指针拷贝循环（PAYLOAD-RULES 第 2 条：clang 23.1.7 会编成死循环），
全是显式下标循环。

### 5.5 一个目录里还有别的模块

`port/gx9/navlib/` 里还有 `nav_pages.*`（另一个模块，不是我的）。我的脚本只写 `navlib/out/` 下自己的文件，
不删目录、不碰别人的源码；`nav_pages` 的构建用的是 `$TMPDIR`，两边不冲突。

---

## 6. 给 lead 的三句话摘要

1. **模块 300 行 C（`.text 1,992 B` / `.bss 2,077 B` / 无 `.data`）、69 条主机断言全过、集成点就是 `nav_store_load/get/set/dirty/save` 这五个函数**——启动调 `load`、按键调 `set`、关菜单 `if (nav_store_dirty()) nav_store_save()`，编译只需加 `nav_store.o` 和菜单侧的 `-I../navlib`。
2. 写卡走「读旧文件 → 只替换 `LANG_IDX/MENU_STYLE/S9_GUIDE/ACCENT` 四行 → 整体写回 → 读回逐字节比对」，`LANG=zh`/注释/`THEME=2` 等行逐字节保留（T2 整文件相等）；读不到、超 1 KiB、写失败或读回不符一律返回 -1 且一个字节都不写、内存值不变。
3. 三件集成注意：① 缓冲是 static，**不可重入**，只从 NOVA 任务调一次；② `p_fopen` 是全局单流，别在别人持有流时进来；③ `p_recording()` 在 GX9 未映射，所以「录制中不写」做不到，实际规矩就一条——**菜单关闭、按键松开后调一次**。

---

## 附：完整门禁输出

```
build_nav_store.sh: sources
  nav_store.h      87 lines  sha256=9a0e53131af7c068
  nav_store.c      300 lines  sha256=16c274304407fbbc
  test_nav_store.c 516 lines  sha256=1e59c83ce2aa044d
build_nav_store.sh: [1/6] source gate
  [PASS] the source gate is not vacuous (it catches its own canary)
  [PASS] nav_store.c has no libc call and no dynamic memory
build_nav_store.sh: [2/6] host build
  [PASS] host build -> out/test_nav_store.exe
build_nav_store.sh: [3/6] host assertions
  ...
  T9  200 pseudo-random files (fixed seed)
    [PASS] T9 every save answered 0 or -1, never anything else
    [PASS] T9 no crash, every value in range, every successful save round-trips
      159 saved+round-tripped, 41 refused (file too big to rewrite)
  69 assertions, 0 failed
  [PASS] nav_store: 69/69 assertions
build_nav_store.sh: [4/6] ARM freestanding compile + symbol audit
  [PASS] nav_store.c compiles for armv7a-none-eabi (plat.h)
  [PASS] nav_store.c compiles for armv7a-none-eabi (plat_gx9.h, payload header)
  [PASS] nav_store_arm.o undefined symbols = the four card calls only (p_fclose p_file_write p_fopen p_fread)
  nav_store_arm.o: .text 1992 B, .data 0 B, .bss 2077 B
  [PASS] nav_store_arm_gx9.o undefined symbols = the four card calls only
  [PASS] .bss 2077 B = two 1 KiB file buffers + bookkeeping (<= 2112)
build_nav_store.sh: [5/6] link test against the real platform layer
  [PASS] nav_store.o + plat_gx9.o link with --no-undefined (2494 B text)
build_nav_store.sh: [6/6] memory safety (ASan + UBSan, host build only)
  [PASS] ASan+UBSan clean: 69 assertions, 0 failed

build_nav_store.sh: [PASS] all gates -- nav_store is payload-legal and its host assertions hold
```

（`out/` 下保留：`test_nav_store.exe`、`test_nav_store.log`、`nav_store_arm.o`、`nav_store_arm_gx9.o`、
`linktest.elf`、`test_nav_store_asan.log`、`card/NOVAUI.CFG`。）
