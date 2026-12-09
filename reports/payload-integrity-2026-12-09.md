# 载荷自描述 + 载入前校验 + 连续失败熔断（GX9，2026-12-09）

> **状态**：三件交付全部落地、可复跑；**没有改任何现有载荷**（navv4/navv5 由另一 agent 在改，
> 本任务只读；navv4/navv5 目录的 mtime 变化来自那条线，不是本任务）。
> **一句话**：`GX9LDR.BIN` 末尾加 **40 B 自描述尾**（magic / abi / fw / 长度 / CRC / flags），
> 载荷入口用 **3 行**调 `payload_verify()`，失败 `return` 即回原厂路径；卡上 `NOVABAD.CNT`
> 连续 2 次失败由 PC 工具判定"应拒绝加载"（退出码 3）。

---

## 0. 速览

| 交付 | 路径 | 规模 | 验证 |
|---|---|---|---|
| 打包/校验/熔断工具（标准库） | [`kit/payload_seal.py`](../kit/payload_seal.py) | 669 行 | `tests/test_payload_seal.py` **100 断言 / 13 个测试函数**，全过 |
| 载荷内校验器 | [`port/gx9/common/payload_verify.c`](../port/gx9/common/payload_verify.c) · [`.h`](../port/gx9/common/payload_verify.h) | 304 + 116 行 | unicorn 跑真 ARM 目标码：**49 断言**（21 条在 C 驱动里 + 28 条在 Python 侧） |
| ARM 测试驱动 | [`port/gx9/common/test_payload_verify.c`](../port/gx9/common/test_payload_verify.c) | 146 行 | 21 个 bit（全过） |
| unicorn 测试台 | [`port/gx9/common/test_payload_verify_unicorn.py`](../port/gx9/common/test_payload_verify_unicorn.py) | 515 行 | -O1 / -O2 / **-Os** 三档全过 |
| 接入示范（真 GXLD 镜像） | [`port/gx9/common/payload_verify_demo.c`](../port/gx9/common/payload_verify_demo.c) · [`.ld`](../port/gx9/common/payload_verify_demo.ld) | 55 + 16 行 | `entry` 落在 **0x00A13008**，sealed→干活；坏 1 字节 / 无尾→**零写入**并记录裁决 |
| 测试 | [`tests/test_payload_seal.py`](../tests/test_payload_seal.py) | 379 行 | 本节所有负向都在里面 |

复跑（两条，均 exit 0）：

```bash
python -B tests/test_payload_seal.py                     # 100 / 100 assertions, 13 functions
python -B port/gx9/common/test_payload_verify_unicorn.py # 49 PASS / 0 FAIL (C 21, Python 28)
```

本报告的原始输出存档：`port/gx9/common/out/test_output.txt`、`port/gx9/common/out/seal_test_output.txt`。

---

## 1. 现状：为什么"发现问题就 return"是安全且零闪存改动的

刷进 0x03E9F000 槽的 stub（[`port/gx9/loader_gx9.S`](../port/gx9/loader_gx9.S)）在调用载荷前只做两件事
（L124-130，原文）：

```asm
        cmp     r5, #0xC            /* fs_read 返回的字节数 */
        blt     .Ldone
        ldr     r0, [r6]            /* payload magic */
        ldr     r1, pool_magic
        cmp     r0, r1
        bne     .Ldone
```

然后 `blx` 到 `base+9`（L139-141），返回后**唯一**的出口是 `.Ldone`（L144-152）：

```asm
.Ldone:
        add     sp, #0x20
        pop.w   {r0, r1, r2, r3, r4, r5, r6, lr}
        ldr.w   pc, pool_tail       /* = ORIG_CALLEE | 1 = 0x0407C8EE */
```

结论（这就是整个设计的前提，不是猜测）：

1. **载荷不是被 `b`/`bl` 跳进来的，是 `blx r1` 调进来的**——`return` 就是正常返回；
2. 返回后 stub 恢复调用者的 `r0..r6/lr` 并尾跳到原厂被调函数 **0x0407C8EE**（`reports/loader-hook.md` 2.1/2.2）；
3. 载荷"什么都不做直接 return"= **原厂路径 + 零闪存写 + 零 RAM 残留**（不碰任何东西就不会有残留）。

现状缺口：除上面两条外，**代码没有一个字节被校验**——翻位、截断、错固件、错 ABI 都照跑。
stub 改不动（在闪存槽里），但**载荷自己可以在动手之前先验自己**。

---

## 2. 外部借鉴：LumiMod/Luminol（MIT）

任务书给定的四条做法，以及我们具体抄什么、为什么不照抄（**只借结构，没有引入其任何代码**；
该仓库的数字来自任务书，本机未复核该仓库）：

| 他们的做法 | 我们抄什么 | 我们怎么落地 / 为什么不照抄 |
|---|---|---|
| Stage-1 只有 **1,160 B**，**第一次按键才加载**卡上载荷，开机路径不跑第三方代码 | "载荷代码尽量晚、尽量小地进入"这个**原则** | 我们的 stub 是**刷进闪存**的、不能改；但载荷入口可以只做一次 O(n) 的 CRC 再决定跑不跑——把"第三方代码先跑起来"变成"先验再跑" |
| `MODS\LIST.TXT` **显式白名单** | "必须显式声明才允许" | 单载荷场景里白名单退化成 **trailer 门禁**：`abi` / `fw_ver` / `flags` 三项必须与载荷自身编译期常量一致，否则拒绝；比卡上文本白名单更难误用（没有第二个文件会被忘掉） |
| **连续 2 次失败 → 熔断进 safe_mode** | 抄：计数 + 阈值 + 拒绝加载 | `NOVABAD.CNT`（ASCII 数字）+ `fuse` 子命令（退出码 3）。**相机侧不写**这个文件（见 §6），阈值 2 |
| 首次刷入强制 **EEPROM 备份 + safe-updater 门禁** | 抄"不可逆动作前先有门"的思路 | 我们没有 EEPROM 写路径；等价物是"任何异常都回到原厂路径"，本身就是最安全的门 |

明确**不抄**的：他们的 stage-1 引导链、按键触发时机、EEPROM 备份流程——这些绑定他们自己的硬件与
更新器，搬过来只会增加我们这边不可验证的代码。

---

## 3. 格式：GX9S trailer（追加在镜像末尾，40 B）

### 3.1 字段表

| off | size | field | 值 / 语义 |
|---|---|---|---|
| 0x00 | 4 | `magic` | `"GX9S"`（LE 字节 `47 58 39 53`） |
| 0x04 | 2 | `fmt` | u16 = **1**（trailer 格式版本） |
| 0x06 | 2 | `abi` | u16 = 载荷 ABI，**1** = `r0 = loader_status*`、入口在 `+8`、Thumb |
| 0x08 | 4 | `fw_ver` | u32 = 编译该载荷所对的固件版本字；**GX9 V1.5 = 0x0151**（`reports/loader-hook.md:281`：`0x0151 @ 0x3F60002`） |
| 0x0C | 4 | `payload_len` | u32 = **GXLD 头 +4 的 size 字**（镜像长度，**不含** trailer） |
| 0x10 | 4 | `crc32` | u32 = CRC-32/IEEE over `payload[0 .. payload_len)`，与 `zlib.crc32` 逐位一致 |
| 0x14 | 4 | `flags` | u32 = bit0 **要求固件版本精确匹配**；bit1 **只读模式**；其余位一律 fail-closed |
| 0x18 | 4 | `reserved` | 0 |
| 0x1C | 4 | `reserved` | 0 |
| 0x20 | 8 | `pad` | 0（补足 40 B，见 3.2） |

字节序：小端。**`GXLD` 头的 `size`(+4) 与入口(+8) 一个字都不动**；trailer **不计入** `size`。
CRC-32 参数：poly `0xEDB88320`（反射）、init `0xFFFFFFFF`、final xor `0xFFFFFFFF`。
已知答案向量（两侧测试都用它）：`crc32("123456789") == 0xCBF43926`。

### 3.2 40 还是 32？（必须知道的一处规格歧义）

任务书正文写"**40 字节** trailer"，但字段表从 0x00 排到 0x1C，共 **0x20 = 32 B**。
本实现**让两种读法都成立**：字段偏移与字段表逐字节一致，最后 8 B 是**必须为 0 的 pad**，
总长 **40 B**。`verify` 对 pad 非 0 判 `PV_ERR_RESERVED`（fail-closed）。

如果确认 32 B 才是本意：改 `kit/payload_seal.py` 的 `TRAILER_SIZE = 32` 并删掉 pad 检查；
C 侧改 `PV_TRAILER_SIZE 32u`、删 `payload_seal_read()` 里 `+0x20/+0x24` 两次读取与 `payload_verify()`
的 pad 判定；测试里"pad != 0"一条删掉即可。**字段偏移一个都不用动。**

### 3.3 trailer 在哪：不是"最后 40 字节"

"最后 40 字节"有一个洞：把 sealed 文件剪短，tailer 没了，文件就"退化"成老格式——截断会从 FAIL
降级成"无尾、按策略"。所以**位置由 GXLD 的 size 字钉死**：trailer 必须从 `size` 那个偏移开始，
文件必须正好 `size + 40` 字节。

| 条件 | 判定 | rc |
|---|---|---|
| `size < 12` | size 字段从未写过（老工具链产物），老格式 | **1** |
| `size > 实际读到` | 镜像被截断（头还在） | **-3** |
| `size == 实际读到` | 正好是老格式，无尾 | **1** |
| `size + 40 != 文件长度` | 尾被截断，或尾后有多余字节 | **-3** |
| `size` 处 magic != `GX9S` | 老格式+尾部垃圾，或尾 magic 被打坏（无签名时不可区分） | **1** |
| `trailer.payload_len != size` | 长度不符 | **-3** |

最后一行就是**无签名方案的诚实边界**：单个 bit 翻转打在 magic 上时会得到 1（"无尾"）。
**要求必须 sealed 的载荷必须把 1 当失败**——这条写在头文件 POLICY 段里，也写在每条 `verify` 的 note 里。

### 3.4 长度上限

loader 的 `fs_read` 上限 `PAYLOAD_MAX = 0x100000`（1 MiB）。sealed 文件必须 **≤ 1 MiB**，
否则尾根本读不到。所以 `payload_len ≤ 0x100000 - 40 = 0xFFFFD8`；
`seal` 超限直接拒绝（错误信息说明"尾会被截掉"），`verify` 对 >1 MiB 报 `-9`。
现有最大载荷 `GX9LDR_NAVV6.BIN` = 209,944 B，sealed 后 209,984 B，余量 81%。

---

## 4. 工具：`kit/payload_seal.py`

只用标准库（`argparse/json/re/struct/sys/zlib/dataclasses`），无第三方依赖。

### 4.1 命令与退出码

```text
seal   <in.bin> <out.bin> --fw-ver 0x0151 --abi 1 [--flags N] [--fix-size] [--fmt 1]
verify <bin> [--expect-fw 0x0151] [--expect-abi 1] [--json]
strip  <in.bin> <out.bin>          # 去掉尾（重封前用）
fuse   --card <dir> [--limit 2] [--bump] [--reset] [--clear] [--dry-run]
```

| 命令 | 退出码 |
|---|---|
| `verify` | **0 = PASS**；**1 = FAIL**（含"无 trailer"——老格式是结论，不是忽略）；2 = 用法错误（argparse） |
| `seal` | 0 = 写出文件；1 = 拒绝（magic 不对 / size 字不对 / 超 1 MiB / 已封过 / flags 越界） |
| `fuse` | **0 = 可以加载**；**3 = 拒绝加载**（≥阈值，或计数不可读时 fail-closed）；1 = 卡目录/IO 问题 |

`seal` 的设计要点：**要求 `size` 字 == 真实文件长度**。现有链接脚本会 pad 到 0..3 B 补齐
（`build_navv5.sh` 里那段 python 就是在补），所以 navv 系列永远满足；老的手搓 payload `size=0`
会被拒，并提示 `--fix-size`（改写 +4..+7，入口 +8 不动）。

### 4.2 正向输出（真载荷 11,060 B）

```text
$ python kit/payload_seal.py seal port/gx9/common/out/neg2/GX9LDR.BIN .../GX9LDR.SEALED --fw-ver 0x0151 --abi 1 --flags 1
sealed .../GX9LDR.BIN -> .../GX9LDR.SEALED
  image     : 11060 B   (GXLD size word; the trailer is not counted)
  trailer   : 40 B   fmt=1 abi=1 fw_ver=0x0151 flags=0x1 (fw-exact)
  crc32     : 0x940AA412
  file      : 11100 B   (loader cap 1048576 B, 1037476 B headroom)
rc=0

$ python kit/payload_seal.py verify .../GX9LDR.SEALED
payload: .../GX9LDR.SEALED  (11100 B)
  header magic   : GXLD
  header size +4 : 11060
  trailer magic  : GX9S
  fmt            : 1
  abi            : 1
  fw_ver         : 0x0151
  payload_len    : 11060
  crc32          : 0x940AA412   computed 0x940AA412  MATCH
  flags          : 0x00000001   fw_exact=1 read-only=0
  reserved       : 0x00000000 0x00000000  pad=0000000000000000
verdict: PASS  rc=0 (PASS)
rc=0
```

### 4.3 负向输出（真的失败，退出码非 0）

```text
$ python kit/payload_seal.py verify .../FLIP1.BIN      # 代码段第 5000 字节翻 1 bit
  crc32          : 0x940AA412   computed 0x28EA318F  MISMATCH
  note           : trailer crc 0x940AA412, computed 0x28EA318F over 11060 B
verdict: FAIL  rc=-4 (CRC-32 mismatch (image corrupted or truncated mid-payload))
rc=1

$ python kit/payload_seal.py verify .../TRUNC1.BIN     # 砍掉最后 1 字节
payload: .../TRUNC1.BIN  (11099 B)
  trailer        : NONE
  reason         : length mismatch (header size word / trailer payload_len / file length)
  note           : 11099 B file but header size 11060 + trailer 40 need 11100: the trailer is 1 B short
verdict: FAIL  rc=-3 (length mismatch ...)
rc=1

$ python kit/payload_seal.py verify .../OLD.BIN        # 只有镜像，没有尾（老载荷）
  trailer        : NONE
  reason         : no trailer (old format)
  note           : 11060 B image with no trailer (exact size, old format).  It will run unverified.
                   A payload that requires sealing must treat this as a failure: ...
verdict: FAIL  rc=1 (no trailer (old format))
rc=1

$ python kit/payload_seal.py verify .../FW152.BIN      # seal --fw-ver 0x0152 --flags 1
  note           : trailer demands fw_ver 0x0152 (bit0 set), running/expected is 0x0151
verdict: FAIL  rc=-7 (firmware version mismatch (trailer demands an exact match))
rc=1

$ python kit/payload_seal.py verify .../ABI2.BIN       # seal --abi 2
  note           : trailer abi 2 != expected 1
verdict: FAIL  rc=-6 (payload ABI mismatch)
rc=1
```

### 4.4 熔断输出

```text
$ python kit/payload_seal.py fuse --card .../card      # NOVABAD.CNT 内容 "2\n"
counter : 2 (.../NOVABAD.CNT)
limit   : 2 consecutive failures
FUSE BLOWN: 2 failure(s) >= limit 2 -> REFUSE TO LOAD the payload (exit 3)
  clear the counter : python kit/payload_seal.py fuse --card .../card --reset
  or delete         : .../card/NOVABAD.CNT
  next flight       : set HOOK=0 in .../card/NOVAHOLD.CFG, or delete .../card/GX9LDR.BIN
  why manual        : the payload never writes the card; the counter is bumped by the
                      PC-side installer or by hand at the bench (design note, top of file)
rc=3
```

计数文件缺失 = 新卡 = 0；**内容不可读（空文件/非数字/非 ASCII）一律按已熔断处理（退出码 3）**。
卡是 FAT，文件名大小写不敏感：`novabad.cnt` 也能找到并生效（测试覆盖）。

---

## 5. 载荷内校验器：`port/gx9/common/payload_verify.{c,h}`

### 5.1 API

```c
int payload_verify(const void *base, unsigned len_in_header, unsigned avail_len);
int payload_seal_read(const void *base, unsigned avail_len, payload_seal_info *out); /* 只为记录/策略 */
int payload_verify_selftest(void);   /* 19 项自检，返回失败条数（0 = 全过） */
```

`len_in_header` 传 **GXLD 头 +4 的 size 字**，`avail_len` 传**实际读到的字节数**。
两者都在 `loader_status` 里，不需要猜：

```c
typedef struct { u32 open_rc, bytes_read, ret, tries, user[4]; } loader_status;  /* gx9.h，0x03E9F100 */
```

`payload_verify` 会先要求调用者给的 `len_in_header` 与**镜像自己的 size 字**一致（防止调用者拿着一份
过期的头结构去验一个新镜像），再由 `payload_seal_read` 定位/解析。

返回码（与 `kit/payload_seal.py` 逐条一致）：

| rc | 含义 |
|---|---|
| **0** | PASS，可以跑 |
| **1** | **无 trailer**（老格式）——**策略由调用者定**：要求 sealed 的载荷必须当失败 |
| -1 | 参数错 / 不足 12 B（loader 自己的下限） |
| -2 | 不是 GXLD 镜像 |
| -3 | 长度不符：截断 / 尾被截 / 尾后有多余字节 / size 字与调用者视图不一致 |
| -4 | CRC-32 不符 |
| -5 | trailer `fmt` 不是 1 |
| -6 | `abi` 与编译期 `PAYLOAD_ABI_EXPECTED` 不符 |
| -7 | bit0 要求精确固件版本，`fw_ver` 与 `PAYLOAD_FW_EXPECTED` 不符 |
| -8 | flags 有不认识的位（fail-closed） |
| -9 | 传入 >1 MiB（loader 永远给不到这么多） |
| -10 | reserved 字段或 pad 非 0 |

### 5.2 检查顺序（PC 与相机逐条同序）

`arg` → `magic` → `>1MiB` → `调用者 size 字` → `定位（size<12 / size>avail / size==avail /
size+40!=len / 尾 magic / trailer.payload_len）` → `fmt` → `reserved+pad` → `abi` → `flags` →
`fw(bit0)` → `CRC`。

顺序是**契约**：`kit/payload_seal.py:verify_bytes()` 与 `payload_verify()` 用同一顺序、同一返回码，
测试逐条比对（`tests/test_payload_seal.py` 与 `test_payload_verify.c` 的期望值相同）。
CRC 放在最后，是整条链上唯一 O(n) 的一步。

### 5.3 约束满足

| 要求 | 做到没有 | 说明 |
|---|---|---|
| 无动态内存 | ✅ | 没有 malloc；唯一可写内存是 selftest 自己的 80 B 静态缓冲 |
| 无文件 IO | ✅ | 不引用 `fs_*`；`llvm-nm -u` 为空（零未定义符号） |
| 只用指针运算 | ✅ | 全部字节级读写，`-mno-unaligned-access` 下也正确 |
| CRC 表体积 | ✅ | **16 项 nibble 表 = 64 B .rodata**（比 256 项表省 960 B；比纯位运算每人字节约 4 次移位） |
| 不写镜像 | ✅ | `payload_verify` 纯读；unicorn 断言"跑完内存逐字节不变" |
| 无 .data | ✅ | `data = 0`；不依赖载荷的 `__data_load → __data_start` 拷贝，放在 `init_mem()` 之前也安全 |
| 栈 | ✅ | 最坏链 `payload_verify(56B) → payload_seal_read(56B)` = **112 B**，`pv_crc32` 8 B（`-fstack-usage` 实测） |

> `payload_verify_strerror()` 是**故意不做**的：clang 会把字符串 if 链重新合成 12 项跳转表
> （48 B `.data.rel.ro` + 重定位），而有些极简载荷不做 `.data` 拷贝，会拿到坏指针。裁决用数字，
> 码表在头文件与本报告 §5.1。

### 5.4 体积（仓库 LLVM 23.1.7，payload 同款 flags）

编译命令（与 `build_navv5.sh` 的 `$CF` 完全一致）：

```bash
clang --target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC \
      -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access \
      -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections \
      -Wall -Wextra -c payload_verify.c -o payload_verify.o
```

| 配置 | .text | .rodata | .data | .bss | **载荷内合计（text+rodata）** | .o 文件 |
|---|---|---|---|---|---|---|
| 含 selftest（默认） | 1410 | 75 | 0 | 80 | **1485 B** | 5892 B |
| `-DPAYLOAD_VERIFY_NO_SELFTEST` | 606 | 64 | 0 | 0 | **670 B** | 2848 B |

（`.o` 里的 `.ARM.exidx` 88/40 B 与 `.comment`/`.ARM.attributes` 会被载荷链接脚本 `/DISCARD/` 丢掉，
不计入载荷；上表"载荷内合计"只算真正进镜像的 text+rodata。）
对比：navv6 载荷 209,944 B ⇒ 默认 **+0.71%**，关掉 selftest **+0.32%**。
`-Wall -Wextra` 零警告。

**接入示范镜像**（`payload_verify_demo.c` + `payload_verify_demo.ld`）端到端只有 **744 B**（含 8 B GXLD 头），
`entry` 落在 **0x00A13008**（stub 的入口契约）。

### 5.5 自检 `payload_verify_selftest()`（19 项）

CRC 已知答案（`"123456789"=0xCBF43926`、空串=0）、合成镜像 PASS、翻位 CRC、二次调用仍 PASS（无状态）、
无尾=1、截断=-3、尾截断=-3、调用者 size 字不符=-3、GXLD magic=-2、fmt=-5、ABI=-6、fw（bit0 时 -7 / 无 bit0 时 0）、
未知 flag=-8、reserved=-10、pad=-10、CRC 字段=-4、NULL=-1。返回**失败条数**（0 = 全过）。

### 5.6 平台验证（unicorn 跑真 ARM 代码）

| 项 | 结果 |
|---|---|
| 真 payload 样本 | `out/GX9LDR_HOOKDRAW.BIN`（11,060 B，size 字 == 文件长度）封尾后 11,100 B |
| C 侧 21 条 | 全过（mask `0x1FFFFF`） |
| Python 侧 28 条 | 全过（含"跑完内存不变"、`llvm-nm -u` 为空、无 `.data`、zlib 交叉核对、**PC↔相机差分 60 例**） |
| -O1 / -O2 / **-Os** | 三档各 21 条全过（这台 clang 有 `-O1/-Os` 误编译前科，见 PAYLOAD-RULES 第 2 条，所以不信任单一档位） |
| 端到端 demo | sealed → `*(0x00E00000)=0x600D`；翻 1 字节 → **标记不写**、记录 `rc=-4`；无尾 → **标记不写**、记录 `rc=1`；三种情况 `entry` 都返回 0（= 回原厂） |

### 5.7 编译期常量

```c
#define PAYLOAD_ABI_EXPECTED 1u       /* 可用 -DPAYLOAD_ABI_EXPECTED=… 覆盖 */
#define PAYLOAD_FW_EXPECTED  0x0151u  /* 可用 -DPAYLOAD_FW_EXPECTED=0x0152 覆盖（GX9 V1.5） */
```

固件版本故意做成**编译期**常量而不是运行参数：运行时参数会让调用者把"版本要求"关掉。

---

## 6. 熔断：卡上 `NOVABAD.CNT`（协议 + 工具，相机侧不写）

### 6.1 协议

| 项 | 规定 |
|---|---|
| 文件名 | `NOVABAD.CNT`（8.3；FAT 大小写不敏感，工具按大小写不敏感查找） |
| 内容 | ASCII 十进制 + `\n`，允许前后空白；**只允许 1–9 位数字** |
| 语义 | 连续失败次数（安装失败 / 校验失败 / 上机后回滚） |
| 写入者 | **PC 侧工具或人工**：`fuse --bump` / `--reset` / `--clear`。**相机侧永不写** |
| 阈值 | 默认 2（`--limit N` 可调） |
| 判定 | `count >= limit` → 退出码 3，"应拒绝加载"；不可读 → 同样 3（fail-closed） |
| 原子性 | 先写 `NOVABAD.TMP` 再 `os.replace`，拔卡不会看到半行 |

### 6.2 为什么相机侧不写计数（写进设计，不是偷懒）

1. 要失败的载荷，正是你最不希望它去动 FAT 的那个载荷——多一个"写卡写一半"的失败模式；
2. 载荷写卡要先 `fs_open(mode=1)`，而**`mode=1` 会截断文件**（PAYLOAD-RULES 第 8 条真机实测），
   计数文件在重开时会被清空——这个坑没必要在错误处理路径上再踩一次；
3. 相机侧只需要读它**本来就要读**的两个文件（`NOVAHOLD.CFG` / `GX9LDR.BIN`），零新依赖。

### 6.3 两次失败后的人工动作（写进 §4.4 的拒绝信息里）

```bash
python kit/payload_seal.py fuse --card X:            # 看判定；exit 3 = 别加载
python kit/payload_seal.py fuse --card X: --reset    # 清零（写 "0\n"）
python kit/payload_seal.py fuse --card X: --clear    # 或直接删掉 NOVABAD.CNT
```

卡上（相机唯一认的开关）：

```text
a:\NOVAHOLD.CFG   →  HOOK=0        （或直接删 a:\GX9LDR.BIN）
```

### 6.4 边界，直说

这是**操作纪律 + 工具门禁**，不是**强制联锁**：相机不会因为计数是 2 就不加载。
相机侧真正生效的只有 `HOOK=0` / 删 `GX9LDR.BIN`。工具的价值是把"两次了"这件事变成一条
**退出码 3 的硬判定**，让安装脚本/人不会漏看。要变成强制联锁，需要另做一件事（在载荷入口读
`NOVABAD.CNT` 再决定 return）——那会把"载荷读卡"这条依赖引入启动路径，本轮**故意不做**。

---

## 7. 测试与证据

### 7.1 `tests/test_payload_seal.py` — **100 断言 / 13 个测试函数**

| 测试函数 | 覆盖 |
|---|---|
| `test_roundtrip_fields` | 40 B 尾、字段逐项、GXLD 头逐字节不变、size 字不计尾、CRC==zlib、reserved/pad 为 0 |
| `test_cli_roundtrip` | CLI seal 与库一致（确定性）、verify 退出码/输出、`--json` |
| `test_flip_one_byte` | 代码首/中/末字节、CRC 字段、flag 位各翻 1 bit → 全 FAIL；CLI 退出码 1 |
| `test_truncation` | 砍 1 B / 10 B / 41 B / 砍进镜像 / 砍到 <12 B；"砍掉整段尾"正确地回到"无尾"=1 |
| `test_no_trailer` | 老载荷 rc=1、CLI 退出码 1、消息含 "no trailer"、打坏尾 magic → 1 |
| `test_fw_abi_flags` | fw=0x0152 有/无 bit0、abi 不符、flags=3、bit1 可见、未定义 flags 被 seal 拒绝 |
| `test_format_reserved_pad` | fmt=2、两个 reserved、pad 字节、trailer.payload_len 不符 |
| `test_empty_and_max_payload` | **12 B（loader 下限）/ 0xFFFFD8（最大）** 两个边界；超限被拒 |
| `test_seal_refusals` | 非 GXLD、<12 B、size 字不符、`--fix-size` 修复、已封过的输入 |
| `test_strip` | 去尾逐字节还原、无尾文件 no-op |
| `test_fuse_counts` | 0/1/2/3 的退出码、bump 4 次、reset、dry-run 不落盘、clear、缺卡目录=1 |
| `test_fuse_malformed` | 非数字/空文件 → 3；小写文件名也能找到 |
| `test_real_payload` | 真 `GX9LDR_HOOKDRAW.BIN` 封→验→翻位失败→CLI 验 |

### 7.2 ARM 侧 — **49 断言**（`test_payload_verify_unicorn.py`）

- **C 驱动 21 条**（`payload_verify_test_main()` 的 bit0..20）：PASS / 二次 PASS / 首中末字节翻位 -4 /
  砍 1 B -3 / 无尾 1 / magic -2 / 尾 magic 1 / abi -6 / fw+bit0 -7 / fw 无 bit0 0 / 未知 flag -8 /
  fmt -5 / reserved -10 / pad -10 / CRC 字段 -4 / 调用者 size 字 -3 / NULL -1 / 11 B -1 /
  selftest 0 / >1 MiB -9
- **Python 侧 28 条**：符号链接、无未定义符号、无 `.data`、CRC 表存在、真样本 size 字、seal 只加 40 B、
  CRC==zlib、size 字不动、内存不变、直调 PASS/翻位 -4/截断 -3/无尾 1、纯函数、`.o` 无 `.data`、
  **-O2/-Os 各 21 项全过**、端到端 demo 5 条、**差分 60 例（ARM 与 PC 裁决逐例相同）**

### 7.3 复现

```bash
cd <repo>/nova-gx9
python -B tests/test_payload_seal.py                      # 100/100
python -m pytest tests/test_payload_seal.py -q            # 13 passed（同一套，pytest 也能跑）
python -B port/gx9/common/test_payload_verify_unicorn.py  # 49 PASS
```

### 7.4 "负向真的会失败"的机器证据

- `tests/test_payload_seal.py` 里每个负向都是 `eq(P.verify_bytes(...).rc, P.PV_ERR_*)` **且** CLI
  `returncode == 1`；§4.3 贴的是真实终端输出（不是构造的示例）。
- ARM 侧负向在**真目标码**上跑：`payload_verify` 对被改过的 11 KB 真 payload 返回 -4，对截断返回 -3，
  对无尾返回 1（见 `out/test_output.txt`）。
- 端到端 demo 证明"失败 = 什么都不写"：翻 1 bit 后 `0x00E00000` **保持 0**，只写入了裁决记录 `-4`。

---

## 8. 接入步骤（以后哪个载荷怎么用）

以 **navv6 / 未来的 navv7** 为例（navv6 是当前最新；`port/gx9/navv6/navanav.c:1475` 的入口长这样）：

```c
__attribute__((section(".text.entry"), used))
int entry(u32 status)
{
    u32 why, iw, pix;
    rec_t r;
    (void)status;
    init_mem();
    ...
```

### 8.1 载荷源码：3 行（含 include）

```diff
+#include "../common/payload_verify.h"
+
 __attribute__((section(".text.entry"), used))
 int entry(u32 status)
 {
+    const unsigned *gx = (const unsigned *)0x00A13000u;          /* GXLD 头 */
+    if (payload_verify(gx, gx[1], ((const loader_status *)status)->bytes_read) != 0)
+        return 0;                                                /* -> stub .Ldone -> 原厂 0x0407C8EE */
     u32 why, iw, pix;
     rec_t r;
-    (void)status;
     init_mem();
```

- `gx[1]` 就是 `GXLD` 的 size 字；`loader_status.bytes_read` 是卡上实际读到多少字节（**不用猜**）。
- 放在 `init_mem()` **之前**也安全：校验器没有 `.data`/`.bss`（`data=0`，实测），不依赖载荷的数据搬运。
- 失败时**不要写 `.LOG`**（日志也要读卡/写卡）；要留证据就让 `payload_verify()` 的 rc 由 PC 侧 `verify` 复现。

### 8.2 构建脚本：+1 个编译、+1 个链接参数

```diff
 CF="--target=armv7a-none-eabi ... -Wall -Wextra ..."
+clang $CF -DPAYLOAD_VERIFY_NO_SELFTEST -c ../common/payload_verify.c -o "$OUT/payload_verify.o"
 clang $CF -c navanav.c -o "$OUT/navanav.o"
 ...
-ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" ...
+ld.lld -T navanav.ld --entry=entry --no-undefined --gc-sections "$OUT/navanav.o" "$OUT/payload_verify.o" ...
```

产物只多 **670 B**（关掉 selftest）。测试构建不要加 `-DPAYLOAD_VERIFY_NO_SELFTEST`，这样
`payload_verify_selftest()` 可以在 unicorn 里被调用。

### 8.3 发布流程（PC 侧，一条链）

```bash
# 1) 构建出载荷（size 字必须 == 文件长度；现有 build_navv*.sh 已经保证）
sh port/gx9/navv6/build_navv6.sh

# 2) 封尾：载荷依赖 GX9 V1.5 的固定地址 ⇒ 必须 --flags 1（要求固件版本精确匹配）
python kit/payload_seal.py seal out/GX9LDR_NAVV6.BIN out/GX9LDR_NAVV6.SEALED \
       --fw-ver 0x0151 --abi 1 --flags 1

# 3) 上卡前自检（exit 0 才继续）
python kit/payload_seal.py verify out/GX9LDR_NAVV6.SEALED

# 4) 拷到卡上改名 8.3：GX9LDR.BIN（连同 NOVAHOLD.CFG）
#    注意：文件名必须还是 GX9LDR.BIN —— stub 只认这个名字

# 5) 每次起飞前（或安装脚本里）：
python kit/payload_seal.py fuse --card X:\        # exit 3 -> 不要装/不要飞这个载荷
# 6) 失败一次：
python kit/payload_seal.py fuse --card X:\ --bump # 记一次；到 2 就熔断
```

### 8.4 接入检查表

| 项 | 要求 |
|---|---|
| 入口位置 | 仍在 `base+8`（链接脚本 `.hdr` 8 B + `.text.entry`）；demo 实测 `0x00A13008` |
| 第一件事 | 先 `payload_verify`，再碰任何 RAM/闪存/卡 |
| 失败动作 | 只 `return 0`，不写日志、不写卡、不改任何字节 |
| 固件版本 | `-DPAYLOAD_FW_EXPECTED` 与封尾的 `--fw-ver` 必须相等；有固定地址依赖就 `--flags 1` |
| 体积 | 载荷 ≤ 1 MiB − 40；现有 209 KB 余量充足 |
| 老载荷 | 不封尾 = 老格式 = rc 1；**接入后如果策略是 strict，要同时更新卡上的载荷**，否则老 BIN 会被拒 |
| 签名 | **没有**。CRC 只防"意外损坏"，不防"有人故意重封"——见 §9 |

---

## 9. 已知限制 / 本轮特意没做的

1. **无签名/无认证**：任何拿到卡的人都能重算 CRC 重新封尾。CRC 的定位是"防意外损坏 + 防错固件/错 ABI"，
   不是防篡改。真要防篡改，下一步是 ECDSA（P-256）或 HMAC，密钥放载荷里等于没有——所以本轮不做假安全。
2. **打坏 trailer magic 会退化成 rc=1**（无尾）。无签名时无法区分"老格式"与"尾被破坏"；要求 sealed 的
   载荷必须把 1 当失败，这是策略问题，头文件 POLICY 段和每条 note 都写明了。
3. **相机侧不写计数**（§6.2），所以熔断是"工具 + 人工"，不是强制联锁。
4. **40 B vs 32 B**：按 40 实现（32 B 字段 + 8 B 必需 pad），两种读法都兼容；改动点见 §3.2。
5. **只在 unicorn 上验证过**，没有真机。上真机前按 PAYLOAD-RULES 第 1 条仍然要跑真二进制；
   `fs_read` 的 `avail_len` 语义（返回字节数 vs 错误码 `0x8000xxxx`）在真机上要再确认一次：
   本校验器把 `avail_len` 当"读到的字节数"用，若固件在短读时返回错误码，`-1`（参数错）会先拦住。
6. **没有接入任何现有载荷**（按要求没动 navv4/navv5、navv3/navv2、novahold/novanav/hookdraw/repo）。
   接入代码在 §8，随时可以落到 navv6/下一个载荷。

---

## 10. 文件索引（本轮新增）

| 文件 | 说明 | sha256（前 16） |
|---|---|---|
| `kit/payload_seal.py` | seal / verify / strip / fuse | `a591003e50e165f8` |
| `port/gx9/common/payload_verify.h` | 协议常量 + API + 返回码 | `28cfed561ba45e32` |
| `port/gx9/common/payload_verify.c` | 校验器 + CRC 表 + 自检 | `eb9f0c8d17eabef2` |
| `port/gx9/common/test_payload_verify.c` | 21 条 bit 驱动 | `e6df91373f7d6606` |
| `port/gx9/common/test_payload_verify_unicorn.py` | unicorn 测试台（49 断言） | — |
| `port/gx9/common/payload_verify_test.ld` | 测试镜像链接布局（0x00B00000） | — |
| `port/gx9/common/payload_verify_demo.c` | 接入示范（真 GXLD 镜像 744 B） | — |
| `port/gx9/common/payload_verify_demo.ld` | 示范镜像链接布局（0x00A13000） | — |
| `tests/test_payload_seal.py` | 100 断言 | `448a3d0236f3336f` |

（sha256 只用于本报告写作时的定位，改代码后会变。）
