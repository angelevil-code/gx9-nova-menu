# GX9 版 loader stub：设计、汇编清单与验证

> 2026-12-05 · `loader-stub` · 项目 NOVA-GX9
>
> **输入（只读）**：`reports/loader-hook.md`（钩子/槽位/6 个外部目标）、`port/gx9/sdk/gx9.h`（文件 API 与 cache 函数）、
> `out/gx9_memplan.json`（`layout.payload_base`）、`out/loader_analysis/loader_v6_disasm.txt` +
> `out/loader_analysis/loader_v6_blob.bin`（GX80 v6 参照）、`out/loader_analysis/bl_encode_check.json`、
> `repo/installer/data/targets.json`、`repo/installer/project/loader/loader_v6_final.json`。
>
> **本轮只写了 4 个文件**：`port/gx9/loader_gx9.S`、`port/gx9/check_loader.py`、`out/loader_gx9.bin`、
> `reports/loader-stub.md`。其它文件未改（构建中间产物落在系统临时目录，脚本自带清理）。
>
> 标注沿用 `reports/loader-hook.md` 的约定：`[O]` 直接观测、`[D]` 由观测机械推导、`[I]` 推断。
>
> **这不是刷机方案。** 本文产出的是一段**待写入 flash 的机器码 + 它的验证链**，不含任何让相机接受、
> 写入或回滚的步骤；GX9 的进程侧通路、变砖恢复都还没有任何证据（见 §6）。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 产物 | `out/loader_gx9.bin`，**288 字节**，sha256 `aab8795b41cff717f3a14187a926147986fae9ea5ea66c025bfa5db75b93fadf` |
| 实际占用 | 代码窗 256 B 里用了 **152 B**（代码 100 B + 路径 14 B + 对齐 2 B + 字面量池 36 B），余 104 B；再加 32 B 的 `loader_status` 初始像 = 288 |
| 链接地址 / 入口 | `0x03E9F000`，Thumb，入口 `_start`（ELF `e_entry = 0x03E9F001`，Thumb 位） |
| 行为 | `tries++` → 开 `a:\GX9LDR.BIN` → 读 1 MiB 到 `0x00A13000` → 校验 `"GXLD"` → `dcache_clean` / `icache_invalidate_all` → `blx (base+9)` → 用原始 `r0..r6/lr` **尾调** `0x0407C8EE` |
| 指令条数 | 45 条 = 44 条有效 + 1 条对齐 `nop`；编码上 40 条 2 字节 + 5 条 4 字节 = **100 B** |
| 6 个绝对目标 | 全部来自 `port/gx9/sdk/gx9.h`，1 个 `[D]`（`fs_open`，结构同构）、其余 exact 孪生 |
| `loader_status` | `0x03E9F100`，`{open_rc@+0, bytes_read@+4, ret@+8, tries@+C}` |
| 自动检查 | `python port/gx9/check_loader.py` → **57 项全过**（含重建逐字节比对、逐条反汇编审计、GX80 残留扫描、与 `gx9.h`/`memplan`/`loader-hook.md` 的交叉核对） |
| 负向测试 | 5 类人为破坏全部被抓（尺寸、地址漂移、池字被改、文件名回退、超长），见 §4.4 |
| 不能声称 | 没有上机、没有模拟器、没有刷写；钩子置信度仍是 0.9（`reports/loader-hook.md` §2.2），不是 1.0 |

---

## 1. 设计

### 1.1 与 GX80 loader v6 的逐步对照

GX80 侧的事实全部取自 `out/loader_analysis/loader_v6_disasm.txt`（v1.3 变体，与明文逐字节一致）。

| # | 步骤 | GX80 v1.3（`0x3F000`） | 本 stub（`0x3E9F000`） |
|---|---|---|---|
| 1 | 保存入参 | `push {r0-r6,lr}` / `sub sp,#0x20` | 同 |
| 2 | 取两个基址 | `ldr r4,[pc]` → `0x3F100`；`ldr r6,[pc]` → `0x800000` | `0x03E9F100` / `0x00A13000` |
| 3 | `tries++` | `ldr r0,[r4,#0xC] / adds #1 / str` | 同 |
| 4 | 开文件 | `fs_open(sp, "a:\GX80LDR.BIN", 2, 0)` = `0x317850` | `fs_open(sp, "a:\GX9LDR.BIN", 2, 0)` = `0x04209A2C` |
| 5 | 存 `open_rc`，失败就收尾 | `str r0,[r4]` / `cbnz r0,done` | 同 |
| 6 | 读 1 MiB | `fs_read(sp, 0x800000, 0x100000)` = `0x31795C` | `fs_read(sp, 0x00A13000, 0x100000)` = `0x04209BEA` |
| 7 | 存 `bytes_read`，关文件 | `str r0,[r4,#4]` / `mov r5,r0` / `fs_close` = `0x31794E` | 同结构，`0x04209BDC` |
| 8 | 短文件 / magic | `cmp r5,#0xC; blt`；`ldr r0,[r6]; cmp "GXLD"; bne` | 同 |
| 9 | 清 cache | `blx 0x43423C`（ARM）/ `blx 0x434350`（ARM） | `blx 0x0432688C` / `blx 0x043269A0`（都是偶数 = ARM 态，见 §5.2） |
| 10 | 跑 payload | `add.w r1,r6,#9` / `mov r0,r4` / `blx r1` / `str r0,[r4,#8]` | 同（`r0 = &loader_status` 是 payload 的唯一入参） |
| 11 | 收尾 | `add sp,#0x20` / `pop.w {r0-r6,lr}` / `b.w 0x1A7862` | `add sp,#0x20` / `pop.w {r0-r6,lr}` / `ldr.w pc,<pool>` → `0x0407C8EE` |

**第 11 步是整个设计的要害**：`pop` 把**调用者原本的** `r0..r6/lr` 还回去，然后**跳转**（不是调用）到钩子点
原本要调的那个函数。于是那个函数看到的寄存器、栈和返回地址与"没装 loader"时完全一样，固件无法察觉。

### 1.2 寄存器与状态契约

| 项 | 约定 | 为什么 |
|---|---|---|
| 入口态 | Thumb | 钩子点是一条 32 位 `bl`（`ff f7 5d fc`），不换态 |
| 被改的寄存器 | `r0-r6`（都先压栈）、`lr`（压栈） | 尾调前全部 `pop` 还原 |
| 不碰的寄存器 | `r7-r11`（含 `sb/sl/fp`） | 它们是 ABI 的被调者保存寄存器，但**本 stub 不压它们**，所以一条也不能动 |
| 标志位 | 会被 `cmp` 改掉 | 任何 `bl` 本来就不传递标志；GX80 同样 |
| 栈 | `push` 8 字 + `sub #0x20`（`fs_file`），尾部对称回收 | 8 字节对齐保持 |
| 内存 | 只写 `loader_status` 的 4 个字 + payload 窗口 | 检查器断言 `loader_status` 的访问偏移恰为 `{0,4,8,C}` |
| 调用约定 | `fs_*` 是 Thumb（`gx9.h` 里 `addr|1`）；`dcache_clean`/`icache_invalidate_all` 是 ARM（地址保持偶数，`gx9.h` 明确写了 "ARM-mode, address kept even"） | 状态位由文字池里的奇偶性承载，检查器逐字校验 |
| 被调者保存假设 | `fs_*`/cache 函数会保存 `r4-r11` | 继承 GX80 的同一个假设；不成立则 GX80 的 loader 当年也不会工作 |

### 1.3 为什么每个调用都从文字池取地址，而不是 `bl <绝对地址>`

**实测（本机 tools/llvm，clang 23.1.7 / llvm-mc）**：

```
    .thumb
_start:
    nop
    bl 0x100        →  f000 f880   @ imm = #0x100   落在 0x10106，不是 0x100
    b.w 0x200       →  f000 b900   @ imm = #0x200   落在 0x1020a
```

也就是说 **llvm-mc 把裸数字分支操作数当成"位移"而不是"目标地址"**（GNU as 相反）。这意味着：

- 想写 `bl 0x04209A2C` 的人会得到"落在 `0x…+0x36AA2C` 的某处"，**每条调用都会按该指令的偏移量错位**；
- 把 GX80 blob 的字节逐个改成 GX9 地址这种"手改机器码"的做法，会因为同一个 4 字节编码规则（PC 相对）
  在两边都成立而侥幸正确 —— 但**用本工具链重汇编时不会**。

因此本 stub 一律走「`ldr rX, <pool>` + `blx rX`」/「`ldr.w pc, <pool>`」：

1. 与指令位置无关，不存在错位；
2. 不需要链接器重定位（`ld.lld -Ttext` 即可，无需 `.ld` 脚本，符合"只写 4 个文件"的约束）；
3. 六个绝对目标落成**一张连续、可 grep 的表**（`+0x74..+0x97`），检查器和上机调试的人都能直接核对、直接改；
4. 代价：池从 GX80 的 3 字（12 B）变成 9 字（36 B），总体仍只用 152/256 B。

### 1.4 「288 字节」到底是什么

GX80 那个 288 B 的 blob，末尾 32 B 其实是 `loader_status` 的**初始像**，不是代码：

| 区段（相对槽基址） | GX80 `0x3F000` | GX9 `0x3E9F000` | 内容 |
|---|---|---|---|
| `+0x00..+0x5B` / `+0x00..+0x63` | 92 B 指令 | **100 B 指令** | 见 §2 |
| `+0x60..+0x6D` / `+0x64..+0x71` | `"a:\GX80LDR.BIN\0"`（14 B） | `"a:\GX9LDR.BIN\0"`（13 B + 对齐 = 14 B） | 卡上路径 |
| `+0x70..+0x7B` / `+0x74..+0x97` | 3 个字（12 B） | **9 个字（36 B）** | 状态块/装载址/magic（GX80）+ 六个目标（GX9） |
| `+0x7C..+0xFF` / `+0x98..+0xFF` | `FF` 填充 | `FF` 填充（104 B） | 空洞填充，与安装器写 GX80 时同一手法 |
| `+0x100..+0x11F` | 全 0 | 全 0 | `loader_status`：`{open_rc, bytes_read, ret, tries}` + 保留 |

所以"≤288"实际是两条约束：**(a) 代码+字符串+池必须严格落在 `+0x100` 以下；(b) 后面 32 B 必须是 0**。
两条都由构建本身强制：源码用 `.org 0x100, 0xFF` 收口，写超了汇编器直接报
`invalid .org offset '256' (at offset 'N')`（§4.4 实测）。

### 1.5 与 GX80 blob 的差异清单（这就是"移植面"）

| 差异 | GX80 | GX9 | 等级 |
|---|---|---|---|
| 槽基址 | `0x3F000` | `0x3E9F000`（= 程序基址 `0x03E80000` + `0x1F000`） | [O] |
| 状态块 | `0x3F100` | `0x3E9F100`（同 `+0x100` 关系） | [D] |
| payload | `0x800000` | `0x00A13000`（`out/gx9_memplan.json`） | [D] |
| 5 个外部目标 | `0x317850/0x31795C/0x31794E/0x43423C/0x434350` | `0x04209A2C/0x04209BEA/0x04209BDC/0x0432688C/0x043269A0` | [D]/[O] |
| 尾调目标 | `0x1A7862` | `0x0407C8EE` | [O] |
| 文件名 | `a:\GX80LDR.BIN` | `a:\GX9LDR.BIN`（**参数化宏，无数值证据**） | [I] |
| 调用编码 | `bl/blx` 立即数（安装器用别的方式生成） | 文字池间接（§1.3） | [O] |

---

## 2. 汇编清单（`check_loader.py -v` 原样输出）

```
  addr      bytes        instruction              resolved meaning
  --------------------------------------------------------------------------
  03E9F000  7fb5         push {r0, r1, r2, r3, r4, r5, r6, lr}
  03E9F002  88b0         sub sp, #0x20
  03E9F004  214c         ldr r4, [pc, #0x84]      -> loader_gx9_pool_status = 0x03E9F100
  03E9F006  224e         ldr r6, [pc, #0x88]      -> loader_gx9_pool_payload = 0x00A13000
  03E9F008  e068         ldr r0, [r4, #0xc]
  03E9F00A  0130         adds r0, #1
  03E9F00C  e060         str r0, [r4, #0xc]
  03E9F00E  6846         mov r0, sp
  03E9F010  0ff25001     addw r1, pc, #0x50       -> 0x03E9F064 (ldr_name)
  03E9F014  0222         movs r2, #2
  03E9F016  0023         movs r3, #0
  03E9F018  164d         ldr r5, [pc, #0x58]      -> loader_gx9_pool_fs_open = 0x04209A2D
  03E9F01A  a847         blx r5                   -> r5 <- loader_gx9_pool_fs_open
  03E9F01C  2060         str r0, [r4]
  03E9F01E  d8b9         cbnz r0, #0x3e9f058
  03E9F020  6846         mov r0, sp
  03E9F022  3146         mov r1, r6
  03E9F024  4ff48012     mov.w r2, #0x100000
  03E9F028  134b         ldr r3, [pc, #0x4c]      -> loader_gx9_pool_fs_read = 0x04209BEB
  03E9F02A  9847         blx r3                   -> r3 <- loader_gx9_pool_fs_read
  03E9F02C  6060         str r0, [r4, #4]
  03E9F02E  0546         mov r5, r0
  03E9F030  6846         mov r0, sp
  03E9F032  124b         ldr r3, [pc, #0x48]      -> loader_gx9_pool_fs_close = 0x04209BDD
  03E9F034  9847         blx r3                   -> r3 <- loader_gx9_pool_fs_close
  03E9F036  0c2d         cmp r5, #0xc
  03E9F038  0edb         blt #0x3e9f058
  03E9F03A  3068         ldr r0, [r6]
  03E9F03C  1549         ldr r1, [pc, #0x54]      -> loader_gx9_pool_magic = 0x444C5847
  03E9F03E  8842         cmp r0, r1
  03E9F040  0ad1         bne #0x3e9f058
  03E9F042  3046         mov r0, r6
  03E9F044  2946         mov r1, r5
  03E9F046  0e4b         ldr r3, [pc, #0x38]      -> loader_gx9_pool_dcache = 0x0432688C
  03E9F048  9847         blx r3                   -> r3 <- loader_gx9_pool_dcache
  03E9F04A  0e4b         ldr r3, [pc, #0x38]      -> loader_gx9_pool_icache = 0x043269A0
  03E9F04C  9847         blx r3                   -> r3 <- loader_gx9_pool_icache
  03E9F04E  06f10901     add.w r1, r6, #9
  03E9F052  2046         mov r0, r4
  03E9F054  8847         blx r1                   -> r1 <- payload base + 9 (Thumb bit set)
  03E9F056  a060         str r0, [r4, #8]
  03E9F058  08b0         add sp, #0x20
  03E9F05A  bde87f40     pop.w {r0, r1, r2, r3, r4, r5, r6, lr}
  03E9F05E  dff828f0     ldr.w pc, [pc, #0x28]    -> loader_gx9_pool_tail = 0x0407C8EF
  03E9F062  00bf         nop
```

逐条说明（按块）：

- `push/sub sp`：`fs_file` 是 `gx9.h` 里的 32 字节对象（`u8 raw[0x20]`），栈上给它留位，与 GX80 一样。
- `ldr r4/r6`：两个"基址"从池里取；`r4` 全程当状态块指针，`r6` 当 payload 基址。
- `03E9F010 addw r1,pc,#0x50`：`ADR`。**注意它是 4 字节的宽形式**——标签是外部符号，汇编器不肯用 2 字节窄形式
  （GX80 那个手搓 blob 是 2 字节）。功能一致，只是多占 2 B。
- 三次 `fs_*`：`r0/r1/r2/r3` 按 `gx9.h` 的签名摆参数；**打开那次用 `r5` 当调用暂存**，因为 `r3` 是第四个实参。
- `cmp r5,#0xC`：与 GX80 同一个门限（至少要凑出一个头）。`"GXLD"` 是 `[+0]`，payload 入口是 `[+8]`。
- 两次 cache 调用：地址池字是**偶数**（`0x…88C` / `0x…9A0`），`blx r3` 会切到 **ARM 态**，返回时 `bx lr`（`lr` 的 bit0=1）切回 Thumb。
- `blx r1`：`r1 = r6 + 9`，即 `0x00A13009` → Thumb 入口 `0x00A13008`；`r0 = r4` 把状态块指针交给 payload。
- `ldr.w pc`：架构上的分支（B1/B2 类），池字 `0x0407C8EF` 是奇数 → 落到 Thumb `0x0407C8EE`。
  它是"不占寄存器"的尾跳；换成 `bx rX` 就必须先占一个寄存器，而 `r0-r6` 这时已经还原成调用者的值了。

---

## 3. 每个常量的出处

| 常量 | 值 | 出处 | 等级 |
|---|---|---|---|
| 槽基址 `SLOT_BASE` | `0x03E9F000` | `reports/loader-hook.md` §2.3（= 程序基址 `0x03E80000` + `0x1F000`；该 256 B 块哈希 `3d6876a0…` 与 GX80 `blocks.ldr.official` 相同，证明两侧是同一形态的 `FF` 空洞） | [O] |
| `LOADER_STATUS` | `0x03E9F100` | 推导：槽 + `0x100`，即 GX80 的 `0x3F000→0x3F100` 关系 | [D] |
| `PAYLOAD_BASE` | `0x00A13000` | `out/gx9_memplan.json` → `layout.payload_base`（空洞 `0x9F0000..0xC40000`） | [D] |
| `PAYLOAD_MAX` | `0x00100000` | `repo/installer/data/targets.json` `max_len`（GX80 同值）；卡在 `payload+1 MiB = 0x00B13000 < journal 0x00B1D800` | [O] |
| `LDR_MAGIC` | `0x444C5847` | `out/loader_analysis/loader_v6_disasm.txt`（`"GXLD"`） | [O] |
| `FS_OPEN` | `0x04209A2C` | `port/gx9/sdk/gx9.h`（原 `0x31777c/0x317850`；222 B，与 v1.3 的 220 B **同构**，不是 exact） | [D] 高 |
| `FS_READ` | `0x04209BEA` | `port/gx9/sdk/gx9.h`（exact 62 B） | [O] |
| `FS_CLOSE` | `0x04209BDC` | `port/gx9/sdk/gx9.h`（exact 14 B） | [O] |
| `DCACHE_CLEAN` | `0x0432688C` | `port/gx9/sdk/gx9.h`（exact 84 B，ARM 态，地址偶数） | [O] |
| `ICACHE_INV_ALL` | `0x043269A0` | `port/gx9/sdk/gx9.h`（exact 72 B，ARM 态，地址偶数） | [O] |
| `ORIG_CALLEE` | `0x0407C8EE` | `reports/loader-hook.md` §2.1/§2.2（`FUN_001a7862` 的 exact 158 B 孪生） | [O] |
| 钩子点 | `0x0407D030`，原 `bl 0x0407C8EE` | `reports/loader-hook.md` §2.2；钩子改指后应是 `21 f6 e6 ff`（`bl 0x3E9F000`，偏移 `-0x1DE034`），检查器已复算并与 `out/loader_analysis/bl_encode_check.json` 对齐 | [O]/[D] |

反向核对方向也是自动化 的：`check_loader.py` **每次都重新解析 `gx9.h`**，把 `fs_open/fs_read/fs_close/
dcache_clean/icache_invalidate_all` 的值和 `.S` 里的宏逐项比对；一旦 `gx9.h` 里出现
`#error "gx9 unresolved: …"`（头文件是 fail-closed 的），检查器直接 **ABORT**，拒绝为一段"跳向猜测地址"
的 stub 出具合格结论（§4.4 的 N2 就是这么被拦下的）。

---

## 4. 构建与验证

### 4.1 构建

```bash
cd nova-gx9 && . tools/env.sh          # tools/llvm/bin（clang 23.1.7 / lld 23.1.7）
clang --target=armv7a-none-eabi -march=armv7-a -mthumb -c -o /tmp/l.o port/gx9/loader_gx9.S
ld.lld -Ttext=0x03E9F000 -e _start -o /tmp/l.elf /tmp/l.o
llvm-objcopy -O binary /tmp/l.elf out/loader_gx9.bin
```

说明：**没有写 `.ld` 脚本**（本轮只允许写 4 个文件）。`-Ttext=0x03E9F000` 把 `.text` 放到槽位，
源码用 `.org 0x100, 0xFF` + `.fill 32,1,0` 收口，得到与链接脚本等价的布局；
`.` `--only-section=.text` 与整镜像逐字节相等这一点由检查器断言（"`.text` carries all image bytes"）。

### 4.2 `check_loader.py` 检查了什么（57 项）

| 组 | 内容 |
|---|---|
| [0] 证据 | 重新解析 `gx9.h`，5 个入口点必须仍被解析，且与 `.S` 的宏逐项相等；有 `#error` 就 ABORT |
| [1] 构建 | 重建 → 与 `out/loader_gx9.bin` **逐字节相等**（sha256 打印）；`.text` 独占镜像；ELF 入口 = 槽基址；6 个符号存在；`_start` 在槽位；代码+串+池 ≤ `+0x100`；镜像终止于 `+0x120` |
| [2] 形状 | ≤288 B；=288；`+0x100..+0x11F` 全 0；`+code_end..+0xFF` 全 `FF`；`"GXLD"` 恰好一次；路径是 `a:\….BIN` 且与源码 `LDR_FILE` 默认值一致 |
| [3] 外部证据 | `PAYLOAD_BASE == memplan.layout.payload_base`；1 MiB 读窗 < journal 且 < slot_end；4 KiB 对齐；`loader-hook.md` 仍写着 `0x0407D030/0x0407C8EE/0x3E9F000`；钩子字节重编码 == 记录值 |
| [4] 逐条反汇编 | 代码区恰好解码一次（0..100 B）；9 个字面量池字逐个比对；6 个目标的 Thumb/ARM 奇偶约定；5 个调用点顺序；payload 入口 = `base+9`；尾跳是最后一条（其后只允许对齐 `nop`）；`loader_status` 访问偏移恰为 `{0,4,8,C}`；**所有 PC 相对字面量都落在镜像内**；**没有任何指令立即数等于 GX80 地址**；寄存器保存/恢复恰为 `r0-r6,lr` |
| [5] 残留扫描 | 全镜像按两种字节序搜 18 个 GX80 地址 + `"GX80"` / `"GX80LDR"` / `"a:\GX80"` 字符串 |
| [6] 布局算术 | 打印 payload/1 MiB 窗/journal/stub/slot 的数值，断言 payload 在 NOVA.BIN 之前 |

被审计的字节是**已发布的 `out/loader_gx9.bin`**（尺寸正确时），不是内存里的重建结果，
所以"文件被谁改过一个字"也能被抓到（§4.4 N3）。

### 4.3 验证输出

```
$ python port/gx9/check_loader.py -v
==============================================================================
loader_gx9 check  --  GX9 card-boot loader stub
  source : port/gx9/loader_gx9.S
  image  : out/loader_gx9.bin
  slot   : 0x03E9F000   loader_status: 0x03E9F100   payload: 0x00A13000
==============================================================================
...
  literal pool 0x03E9F074..0x03E9F098  (all absolute GX9 values live here)
  symbol                       expected   in image   state  result
  loader_gx9_pool_fs_open      0x04209A2D 0x04209A2D Thumb  ok
  loader_gx9_pool_fs_read      0x04209BEB 0x04209BEB Thumb  ok
  loader_gx9_pool_fs_close     0x04209BDD 0x04209BDD Thumb  ok
  loader_gx9_pool_dcache       0x0432688C 0x0432688C ARM    ok
  loader_gx9_pool_icache       0x043269A0 0x043269A0 ARM    ok
  loader_gx9_pool_tail         0x0407C8EF 0x0407C8EF Thumb  ok
  loader_gx9_pool_status       0x03E9F100 0x03E9F100 -      ok
  loader_gx9_pool_payload      0x00A13000 0x00A13000 -      ok
  loader_gx9_pool_magic        0x444C5847 0x444C5847 -      ok
  ...(逐条反汇编见 §2)...
SUMMARY: 57 passed, 0 failed, 0 info
  PASS FS_OPEN == gx9.h fs_open  [0x04209A2C vs 0x04209A2C]
  PASS FS_READ == gx9.h fs_read  [0x04209BEA vs 0x04209BEA]
  PASS FS_CLOSE == gx9.h fs_close  [0x04209BDC vs 0x04209BDC]
  PASS DCACHE_CLEAN == gx9.h dcache_clean  [0x0432688C vs 0x0432688C]
  PASS ICACHE_INV_ALL == gx9.h icache_invalidate_all  [0x043269A0 vs 0x043269A0]
  PASS rebuild is byte-identical to out/loader_gx9.bin  [sha256 aab8795b41cff717f3a14187a926147986fae9ea5ea66c025bfa5db75b93fadf]
  PASS .text carries all image bytes
  PASS ELF entry point == slot base (Thumb bit allowed)  [0x3E9F001]
  PASS _start linked at 0x03E9F000
  PASS code+string+pool fits below slot+0x100  [152 of 256 B used, 104 B headroom]
  PASS image ends at slot+0x120  [got +0x120]
  PASS size <= 288 B (the GX80 slot size)  [288 B]
  PASS size == 0x120 = 0x100 code window + 32 B loader_status  [288 B]
  PASS slot+0x100..+0x11F zeroed (loader_status initial image)
  PASS slot+0x98..+0xFF padded 0xFF like the GX80 installer  [104 B]
  PASS magic "GXLD" present exactly once  [1 occurrence(s)]
  PASS card path is a NUL-terminated a:\....BIN string  ['a:\\GX9LDR.BIN']
  PASS image path == the source LDR_FILE default  ['a:\\GX9LDR.BIN' vs 'a:\\GX9LDR.BIN']
  PASS PAYLOAD_BASE == memplan layout.payload_base  [0x00A13000 vs 0x00A13000]
  PASS 1 MiB read window stops below the journal  [0x00A13000+0x100000 = 0x00B13000 <= 0x00B1D800]
  PASS 1 MiB read window stays inside the memplan slot  [0x00B13000 <= 0x00B33000]
  PASS payload base is 4 KiB aligned
  PASS reports/loader-hook.md still states hook site 0x0407D030
  PASS reports/loader-hook.md still states original callee 0x0407C8EE
  PASS reports/loader-hook.md still states stub slot 0x3E9F000
  PASS bl 0x0407D030 -> slot re-encodes to the recorded hook bytes  [21f6e6ff vs 21f6e6ff]
  PASS instruction region decodes exactly once (0x0..0x64 is code)  [100 of 100 B]
  PASS a data region follows the code (path string + literal pool)  [0x64..0x98]
  PASS prologue saves exactly r0-r6,lr  [{r0, r1, r2, r3, r4, r5, r6, lr}]
  PASS epilogue restores exactly r0-r6,lr  [{r0, r1, r2, r3, r4, r5, r6, lr}]
  PASS stack frame opened and closed exactly once (sub/add sp,#0x20)  [1 sub / 1 add]
  PASS call 1: r5 -> fs_open  [got r5 -> 0x04209A2D, want r5 -> 0x04209A2D]
  PASS call 2: r3 -> fs_read  [got r3 -> 0x04209BEB, want r3 -> 0x04209BEB]
  PASS call 3: r3 -> fs_close  [got r3 -> 0x04209BDD, want r3 -> 0x04209BDD]
  PASS call 4: r3 -> dcache_clean  [got r3 -> 0x0432688C, want r3 -> 0x0432688C]
  PASS call 5: r3 -> icache_invalidate_all  [got r3 -> 0x043269A0, want r3 -> 0x043269A0]
  PASS exactly 5 pool-indirect call sites  [found 5]
  PASS payload entered via blx through payload_base+9  [1 site(s)]
  PASS payload entry computed as base+9 (Thumb bit set)
  PASS exactly one ldr.w pc (tail branch)  [1]
  PASS tail target == ORIG_CALLEE with the Thumb bit  [0x0407C8EF -> Thumb at 0x0407C8EE]
  PASS nothing follows the tail branch except alignment padding  [1 instruction(s) after 0x03E9F05E]
  PASS accesses are exactly {+0,+4,+8,+C} (open_rc/bytes_read/ret/tries)  [+0x0 +0x4 +0x8 +0xC]
  PASS every PC-relative literal lands inside the image
  PASS no instruction immediate equals a GX80 address
  PASS no GX80 address or file-name residue  [clean]
  PASS payload base precedes NOVA.BIN inside the payload image
RESULT: PASS (57 checks)
```

### 4.4 负向测试（证明检查器真的会红）

| # | 人为破坏 | 结果 |
|---|---|---|
| N1 | `out/loader_gx9.bin` 末尾加 1 字节 | `FAIL rebuild differs … [built 288 B, shipped 289 B]` |
| N2 | 把源码 `FS_OPEN` 改成 GX80 的 `0x00317850` 并重建 | `[0] ABORT`：`FAIL FS_OPEN == gx9.h fs_open [0x00317850 vs 0x04209A2C]` —— **在"跳向猜测地址"之前就拒绝出结论** |
| N3 | 只改镜像里池子的第 1 个字 → `0x0031795C` | 4 条红：`rebuild differs`、`pool word …fs_open [want 0x04209A2D got 0x0031795C]`、`call 1: r5 -> fs_open`、`no GX80 address or file-name residue [fs_read v1.3 0x31795C [5c793100]]` |
| N4 | 默认文件名回退成 `a:\GX80LDR.BIN` | `INFO LDR_FILE is not the GX9 default` + `FAIL no GX80 address or file-name residue [string b'GX80'; string b'GX80LDR'; string b'a:\\GX80']` |
| N5 | 在 `.org` 前塞 `0x80` 字节填充（模拟 stub 变胖） | 汇编器直接失败：`error: invalid .org offset '256' (at offset '280')` —— **构建本身 fail-closed** |

（每次负向测试后都从源码重建并复核回 `57 passed`，最终产物 sha256 仍是 `aab8795b…`。）

---

## 5. 还需要真机 / 模拟器确认的点

按"如果它错了，故障会以什么形式出现"排序。**这些都没有被本轮验证过**，任何一条不成立，这条路线就不能往下走。

### 5.1 必须先确认（按判定成本从低到高）

| # | 待确认 | 现在凭什么这么认为 | 判定信号 / 失败表现 |
|---|---|---|---|
| 1 | `0x0407D030` 真的是"每次挂载都会走到"的那条 `bl`，且此时文件系统已可用 | 骨架 LCS 84/94 + 4 个被调者 exact 孪生 + 排除法，置信 0.9（`loader-hook.md` §2.2） | 模拟器在 `0x0407D030` 下断：命中时机应在挂载阶段、`r1 == 1`。**不命中 = 整个设计无对象**；命中但时机太早 = `fs_open` 必失败（`open_rc ≠ 0`，镜头表现为"像没装 loader"） |
| 2 | 程序镜像在运行时确实映射在 `0x03E80000`，`0x3E9F000` 是可执行且可写的 RAM | 链接基址 `T14/T19` 实测；槽是 `FF` 空洞（`loader-hook.md` §2.3） | 钩子改指后第一次挂载就取指，**取指失败 = 当场死机**（不是"没效果"）。这是最硬的判据，也是最危险的一次试验 |
| 3 | `0x3E9F100` 可写 | 与 GX80 的 `0x3F100` 同构；GX80 上"文件里的块 = RAM 里的块"成立 | 不可写 → `str` 触发异常。若只读，`loader_status` 只能让 payload 自己另找地方记，stub 要改成"状态指针由 payload 提供" |
| 4 | `fs_open 0x04209A2C` 的签名/语义与 GX80 一致（唯一一个 `[D]` 目标） | 222 B vs 220 B、错误码分支 `0xA503/0xA404/0xA409` 同构 | 错得最可能的是它。**错签名 → 立刻异常**；能打开但参数顺序不同 → `open_rc` 里出现非 0 的怪值，行为等同"卡上没文件" |
| 5 | `dcache_clean`/`icache_invalidate_all` 仍是 ARM 态、仍吃 `(addr,len)` / `()` | 两个都是 exact 孪生（84 B / 72 B），地址保持偶数 | 若换成 Thumb 或改签名 → `blx` 进 ARM 态执行垃圾，多半当场异常。**上机前先在模拟器单独调一次这两个函数**最省事 |
| 6 | 文件名 `a:\GX9LDR.BIN` | GX80 的命名惯例（`<机型>LDR.BIN`）；GX9 机型码 `MC282`。**仓库里没有任何 GX9 侧的取名证据** | 打不开就退化成"像没装 loader"，**不崩**——所以它是安全的试错项。`LDR_FILE` 是宏，改名只需重编（`clang -DLDR_FILE=…`） |
| 7 | payload 必须重链接到 `0x00A13000`，入口在 `+8`，magic 在 `+0` | `out/gx9_memplan.json` 的 `layout`；`loader-hook.md` §3.1 风险 4（`0xA13000` 依赖 TOC `size` 是"装载尺寸"，即未决项 U1） | 入口不是 `+8` → `blx` 跳错偏移；magic 不对 → 直接尾调（安全） |

### 5.2 如果两个 cache 符号**未解析**的替代方案（本版不需要，但已经把路留好）

本版**不需要**：`port/gx9/sdk/gx9.h` 里这两个符号都被解析了（`0x0432688C` / `0x043269A0`，exact 孪生），
检查器第 [0] 组每次都会重新确认这一点；一旦头文件把它们变成 `#error`，检查器 ABORT。

如果将来它们失效，按这个顺序退：

1. **改池字**（最省事）：`loader_gx9.S` 的两个 cache 目标本来就住在文字池 `+0x80 / +0x84`，
   **只需重编**或**直接改镜像里这 8 个字节**，不动任何指令。这也是"把六个绝对目标放在一张连续表里"的用意。
2. **不传参的替代**：`icache_invalidate_all` 如果找不到，可以用"对 payload 区间做一次 `dcache_clean` 之后再
   `dsb/isb`"近似（ARMv7 上 `dsb; isb` 不足以清 I-cache，但若不改代码段、payload 是首次执行，
   多数核上 I-cache 里本来就没有它的行），**但这属于"没证据的替代"，只能在模拟器里试，不能当结论**。
3. 若要用"寄存器传入"的形态：钩子点只有 4 字节（一条 `bl`），**没法在跳转前塞寄存器**；
   真要传参只能让安装器把目标写进 stub 自己的池里（也就是第 1 条）。这一点写清楚，免得后人以为
   可以在 `0x0407D030` 那条指令上顺手 `movw/movt`。

### 5.3 与 `_todo.json` 的关系（如实说明）

- 钩子点/槽位/状态块这组事实来自 **T22（done）**；
- 地址映射这一类未决项仍是 **T05 / T17 / T36（open）**，本 stub 不解除它们；
- 「loader stub 的 GX9 重汇编」在 `reports/loader-hook.md` §6 里是第 6 项，但 `_todo.json` 里**没有对应条目**。
  本轮任务被限定只写 4 个文件，所以**没有**替它新增一条台账；建议 `lead` 决定是否登记（例如 T40
  「loader stub 重汇编 + payload 重链接」，其中 payload 重链接仍是 `[D]`）。

---

## 6. 风险声明

- **本轮没有、也不可能声称"可以刷"。** 产出是一段机器码和它的静态验证链；离"相机接受并写入"还差
  公钥/签名/容器一致性、GX9 的 USB 服务通道、以及**任何一条可验证的恢复路径**（`reports/loader-hook.md` §3、§4）。
- **GX9 没有公开的变砖恢复方案。** 任何把这段代码写进 flash 的动作都是单向的。
- **验证的边界**：57 项全部是"静态 + 构建期"证据。它们能证明"这段字节就是源码描述的东西、它引用的每个地址
  都指回仓库里某个产物"，**不能**证明"这些地址在真机上就是那个函数"。
- 钩子置信度仍是 **high ≈ 0.9**，不是 1.0（`reports/loader-hook.md` §2.2 的扣分项原样有效：
  容器函数没被 Ghidra 识别，骨架对齐是结构证据而非哈希证据）。
- 本文出现的 `21 f6 e6 ff`（钩子字节）只是**可达性/编码一致性的复算结果**，不是让谁去写它的建议。

---

## 附录 A：288 字节全貌

```
00000000: 7fb5 88b0 214c 224e e068 0130 e060 6846  ....!L"N.h.0.`hF
00000010: 0ff2 5001 0222 0023 164d a847 2060 d8b9  ..P..".#.M.G `..
00000020: 6846 3146 4ff4 8012 134b 9847 6060 0546  hF1FO....K.G``.F
00000030: 6846 124b 9847 0c2d 0edb 3068 1549 8842  hF.K.G.-..0h.I.B
00000040: 0ad1 3046 2946 0e4b 9847 0e4b 9847 06f1  ..0F)F.K.G.K.G..
00000050: 0901 2046 8847 a060 08b0 bde8 7f40 dff8  .. F.G.`.....@..
00000060: 28f0 00bf 613a 5c47 5839 4c44 522e 4249  (...a:\GX9LDR.BI
00000070: 4e00 00bf 2d9a 2004 eb9b 2004 dd9b 2004  N...-. ... ... .
00000080: 8c68 3204 a069 3204 efc8 0704 00f1 e903  .h2..i2.........
00000090: 0030 a100 4758 4c44 ffff ffff ffff ffff  .0..GXLD........
000000a0: ffff ffff ...（FF 到 0xFF）              ...........
00000100: 0000 0000 ...（loader_status 32 B 全 0）    ...........
```

| 偏移 | 长度 | 内容 |
|---|---|---|
| `+0x00..+0x63` | 100 B | 44 条有效指令 + 1 条对齐 `nop` |
| `+0x64..+0x71` | 14 B | `a:\GX9LDR.BIN\0` + 1 B 对齐填充 |
| `+0x72..+0x73` | 2 B | `.p2align 2` 填充（`nop`） |
| `+0x74..+0x97` | 36 B | 9 个字面量：`04209a2d 04209beb 04209bdd 0432688c 043269a0 0407c8ef 03e9f100 00a13000 444c5847` |
| `+0x98..+0xFF` | 104 B | `FF` 填充（槽内余量） |
| `+0x100..+0x11F` | 32 B | `loader_status` 初始像，全 0 |

## 附录 B：两个都叫 "stub" 的东西，别混

| 名字 | 地址 | 是什么 | 谁写 |
|---|---|---|---|
| **loader stub**（本文产物） | `0x03E9F000`（程序 + `0x1F000`，flash 镜像里的 `FF` 空洞） | 288 B，卡上有文件就执行 payload | 安装器写进程序镜像 |
| NOVA stub | `0x00B1EF00`（`out/gx9_memplan.json` → `layout.stub`） | payload 内部的重定位/跳板（与 journal `0xB1D800` 相邻） | payload 构建链 |

`layout.stub` 与本文的 `SLOT_BASE` **没有关系**，别因为都叫 stub 就把 loader 放进 payload 槽里。

---

## 复现

```bash
cd nova-gx9
python port/gx9/check_loader.py          # 57 项检查；退出码 0 = 全绿
python port/gx9/check_loader.py -v       # 附带每条 PASS 的证据
```
