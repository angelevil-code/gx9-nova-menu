# NOVA → DC-GX9 移植规格（施工图）

> 任务 T04。对象：GitHub `frxncyyy/nova`（main，2026-12-05 快照），本地副本 `nova-gx9/repo/`。
> 本文只读 `repo/`，未做任何修改。
>
> **引用约定**：`文件:行号` 若无特别说明，路径相对 `nova-gx9/repo/developer/`（这是上游全部构建/工具/测试的根，`DEVELOPERS.md:59` 明确要求"Everything in `developer/` is run from `developer/`"）。
>
> **证据等级标注**（每条结论后）：
> - `[O]` 观测：源码/文档/数据里直接读到，可逐字复核。
> - `[D]` 推导：由多个观测经机械计算或逻辑推出（给出计算过程）。
> - `[I]` 推断：基于经验/类比，源码里没有直接证据。**施工前必须验证。**
> - `未知`：源码与文档都没有答案，只能上机或反汇编确认。

---

## 0. 一页纸结论（先看这个）

| 项 | 数值 | 出处 |
|---|---|---|
| 固件地址总量（v1.2→v1.3 全量清单） | **917 条唯一地址**（TSV 918 行 = 1 行表头 + 917 行数据） | `tools/port13/addrmap_v12_v13.tsv`；`[D]` 见 §2.2 |
| 原始 literal 命中（含被判定为常量的） | 2480 处 / 1255 个唯一值 | `[D]` 我用 `extract_addrs.py` 的规则独立重算，见 §2.2.2 与 `reports/appendix_census.py` |
| 交给 patch 助手的固件地址 | **89 个**（落在掉电不丢的镜像区间内） | `[D]` 复刻 `tools/mksites.py:25-65` 的采集逻辑 |
| 静态 unhook 表（真正被保护/回滚的站点） | **68 个** | `src/unhook_tab.inc:6`（`#define UNHOOK_N 68`） |
| addr-map 中 `kind` 含 `patch` 的行 | 81 行 | `[D]` 对 TSV 第 2 列做 `|` 拆分统计 |
| **执行重定向 hook（BL / B.W 改写）** | **19 个** | `[O]` 逐模块清点，见 §3.3 |
| 指令形态替换（不跳转，直接换指令） | 6 个 | `[O]` 见 §3.3 |
| 数据/字表写入（`p_poke*` / 表行） | 40+ 个 | `[O]` 见 §3.4 |
| 被 patch 的固件地址（含数据/表） | 89（掉电存活）/ 92（含镜像外） | `[D]` §3.2 |
| 构建产物 | 6 个/风格 ×2 风格 | `build.sh:26,57-58` |
| NOVA 链接地址 | `0x80c000`（NOVA.BIN） / `0x800000`（payload） | `build.sh:18`、`nova_payload.ld:4` |
| 镜像上界 | `0x910000`（硬断言） | `nova.ld:13` |
| 最脆的三处 | ①`src/fwid.h` 四字指纹 ②19 个 hook 站点的原字节契约 ③SD loader 自身的 hook `0x1A7EE0` | §9 |
| **GX9 选址冲突（最紧急）** | GX9 `program` 占 `0x80000..0x9f0000`；NOVA 的 `0x80c000` / `0x800000` / FAR `0x7dd300..0x800000` **全部落在其中** | `[D]` §4.6 |

**最紧急的一条**：按并行任务 T02 已解析出的段表（§4.6），**NOVA 现在的四个地址锚点全部落在 GX9 的 program 镜像内部**（`0x80c000`/`0x800000`/FAR `0x7dd300..0x800000`/上界 `0x910000`）。也就是说，**GX9 的 NOVA 基址必须先重新选址，其它一切工作才有意义**。这不是"改个常量"，是要先在 `0x9f0000..0xc40000`（2.3 MB）或更高处找到并证明一块空闲内存。

**一句话结论**：NOVA 对 GX9 的移植**不是**"再跑一次 port13"。port13 的算法前提是"同一份源码编译两次（v1.2/v1.3），差别只是平移"，而 GX9 是**另一台相机**——没有 v1.3 那样的"第二份 GX9 镜像"可做平移锚点。所以 port13 只能复用它的**契约**（拒绝而非猜测、每站点原字节校验、证据分级）和它的**函数指纹机器**（`fwreloc.py:196-222`），**不能复用平移模型**（`fwreloc.py:117-178`）。这是整个移植工作量的决定性事实。

---

## 1. 构建链

### 1.1 入口与变量

`build.sh` 是唯一入口（`build.sh:1`），`set -e` + `cd "$(dirname "$0")"`（`build.sh:17-18`）。

| 变量 | 默认 | 含义 | 出处 |
|---|---|---|---|
| `$1`（位置参数） | `0x80c000` | `NOVA_BASE`，NOVA.BIN 链接地址 | `build.sh:18` |
| `SDK` | `sdk` | SDK 头目录（`-I$SDK`） | `build.sh:18,38` |
| `FW` | `12` | 固件版本；`13` 触发 port13 | `build.sh:19` |
| `NOVA_GEN13` | 空 | 递归保护：`out/v13/tree` 里的二次调用必须设 `1`，否则无限递归 | `build.sh:20,25,33` |
| `CARD` | 空 | 非空则额外做卡片分发器三件套 | `build.sh:66` |
| `FLAVOUR` | `both` | `release` / `test` / `both` | `build.sh:62` |
| `S9` | `1` | 是否编入 S9 风格菜单（`s9menu`/`natmenu`，`-Os`） | `build.sh:41-42,48` |
| `KEEP` | 空 | 保留 `.elf` | `build.sh:59` |
| `PY` | `python3` | 跑 `mksites.py` / `mkv13.py` | `build.sh:21,34` |
| `GX80_ROOT` | `..` | 固件工作区（放 `decrypted_v12/` 等） | `build.sh:33` |

### 1.2 工具链（实测需求）

- `clang`（`--target=armv7a-none-eabi -mthumb -mcpu=cortex-a7`）、`ld.lld`、`llvm-objcopy`、`llvm-nm`，LLVM ≥ 15；`sh`。`DEVELOPERS.md:63` `[O]`
- 生成器/工具：Python 3 + numpy（`fwreloc.py:24` `import numpy`）、capstone（`static_checks.py:18`）；仿真另需 unicorn 2.x + Pillow（`DEVELOPERS.md:68-69`）`[O]`
- 编译选项全量：`build.sh:38`（`-O3 -ffreestanding -fno-builtin -nostdlib -fno-pic -mno-unaligned-access -ffunction-sections -fdata-sections ...`，加 `-DNOVA_FW=$FW`）`[O]`
  - `-mno-unaligned-access` 是硬要求：`p_code_patch` 对 2 对齐站点按"先写高半字"处理，注释明说"alignment faults may be enabled"（`fw.c:87`）`[O]`
  - `-mcpu=cortex-a7` + `-mfloat-abi=soft`，但 `emu.py:35` 打开 VFP/NEON（固件自己的 settings handler 用 NEON memset）`[O]`

### 1.3 完整流程（`FLAVOUR=both`，默认）

```
build.sh
├─ [FW=13 且 NOVA_GEN13 空]  ──────────────────────────────── 见 §1.5
├─ [FW≠13] 若 $GX80_ROOT/decrypted_v12/program.plaintext.bin 与
│           decrypted_v13/program.plaintext.bin 都存在
│      → PY tools/mksites.py . > src/unhook_tab.inc   （重生成 68 站点表）   build.sh:33-36
├─ FWDEF=-DNOVA_FW=$FW；mkdir -p out out/test                              build.sh:37
├─ LIST = 34 个模块 + (S9=1) s9menu natmenu = 36                                 build.sh:41-42
├─ one(release, out)     ← 并行编译每个 src/$f.c，link，objcopy，nm       build.sh:63
├─ one(test,    out/test) ← 加 -DNOVA_TEST + -u <26 个测试符号>            build.sh:64
└─ [CARD] 编 fwdisp.c → out/card/GX80LDR.BIN；确保 v13 构建存在；
         cp GX80LDR_nova.BIN → NOVA12.BIN / NOVA13.BIN                     build.sh:66-72
```

`one()` 内部（`build.sh:45-61`）`[O]`：

1. `clang $CF [-DNOVA_TEST] -c src/$f.c -o $T/$f.o &`（每个模块一个后台任务）+ `tramp.S`
2. `ld.lld -T nova.ld --defsym=NOVA_BASE=$BASE --gc-sections $LU $T/*.o -o nova.elf`（`build.sh:51`）
3. `llvm-objcopy -O binary` → `NOVA.BIN`；`llvm-nm | sort` → `nova.sym`（`build.sh:52`）
4. 未定义符号检查：`llvm-nm -u` 非空则 **exit 1**（`build.sh:53`）
5. 用 `-DNOVA_PAYLOAD` **重新编译 fw.c**，再 `ld.lld -T nova_payload.ld` → `GX80LDR_nova.BIN` + `nova_payload.sym`（`build.sh:56-58`）—— 注意 payload 不是同一份 `.o` 复用，`fw.c` 要编两次
6. 打印 `_end`（`build.sh:60`）

### 1.4 三个链接脚本

| 文件 | 链接地址 | 关键约束 |
|---|---|---|
| `nova.ld` | `. = NOVA_BASE`（默认 `0x80c000`） | `.text`(含 `.text.entry`/`.rodata`) → `.loadmark` → `.data`（**VMA 在镜像外、LMA 在镜像内**，由 `nova_entry` 拷贝）→ `.bss` → `_end`；`.far 0x7dd300 (NOLOAD)`；断言 `.data ≤ 0x2000`、`_end ≤ 0x90a800`(journal)、`_end ≤ 0x910000`、`__far_end ≤ 0x800000`（`nova.ld:6-17`） |
| `nova_payload.ld` | `0x800000` | `.hdr` 写 `LONG(0x444c5847)`('GXLD') + 长度字；`.text` 前 `ALIGN(0x800)`（**前 2 KiB 只放 header + `nova_entry`**，给卡片分发器复用）；额外断言 `_end ≤ 0x90ff00`、文件 ≤ 1 MiB、`.far ≤ 0x800000`（`nova_payload.ld:4-18`） |
| `fwdisp.ld` | `0x800000` | 整个分发器塞进 2 KiB：`ASSERT(__end <= 0x800800)`；stub ≤ `0xc0` 字节（参数跟在其后）（`fwdisp.ld:4-9`） |

`.data` 的"VMA 镜像外"设计是为了**热重启**：loader 每次卡插入都会把文件重抄一遍，如果 `.data` 初始值在镜像里就会冲掉活变量；现在只冲代码/常量/初始值（`nova.ld:2-5`）`[O]`。这条设计在 GX9 上必须保留 —— 它依赖"loader 会在 NOVA 运行时再次拷贝"这个行为（`build.sh:3`、`fwdisp.c:13-16`）`[O]`。

### 1.5 `mkv13.py` 触发条件与产物

**触发**：`FW=13` 且 `NOVA_GEN13` 未设（`build.sh:20`）`[O]`。

```sh
PY tools/mksites.py . > src/unhook_tab.inc.new            # 先重生成 68 站点表，失败 exit 2   build.sh:22
mkdir -p out/v13 out/v13/test                                                                # build.sh:23
PY tools/port13/mkv13.py "$PWD" "$PWD/out/v13/tree" || exit 2                                # build.sh:24
( cd out/v13/tree && NOVA_GEN13=1 FW=13 SDK=sdk13 sh build.sh "$@" )                         # build.sh:25
for f in NOVA.BIN GX80LDR_nova.BIN nova.sym nova_payload.sym nova.elf novap.elf; do cp …; done  # build.sh:26-27
cp out/v13/tree/V13_REWRITE.tsv out/v13/                                                     # build.sh:28
exit 0                                                                                       # build.sh:30
```

- 产物目录：`out/v13/`（release）+ `out/v13/test/`，文件名与 v1.2 完全相同（`build.sh:27`）`[O]`
- 中间树：`out/v13/tree`（`mkv13.py` 写的源码副本），SDK 换成 `out/v13/tree/sdk13/gx80.h`（`mkv13.py:75,81`）`[O]`
- 被 `mkv13.py` 机械改写的 4 个**布局常量**（不是固件地址，但依赖镜像长度）：`nova.ld`/`nova_payload.ld` 的 `.far 0x7dd300 → 0x7dd400`、`emu.py` 的 `0x7dd2dc → 0x7dd3e0`、`src/plat.h` 的 `(0x7dd300..0x800000 → 0x7dd400..0x800000)`；`want` 参数为 1/1/None/None，前两个模式出现次数必须恰好 1 次，否则 exit 2（`mkv13.py:83-92`）。`plat.h:16` 那一行是注释，所以 `want=None`。`[O]`

### 1.6 产物清单与用途

| 文件 | 用途 | 出处 |
|---|---|---|
| `out/NOVA.BIN` | PC 经 SD monitor 载入的开发版（链接 `0x80c000`） | `build.sh:52`、`ENGINEERING-NOTES.md:378` |
| `out/nova.sym` | 符号表（emu.py / PC 工具读 `nova_state` 等） | `build.sh:52`、`emu.py:27-31` |
| `out/GX80LDR_nova.BIN` | **用户实际用的 SD 启动 payload**（`0x800000`，GXLD 头） | `build.sh:58`、`DEVELOPERS.md:92` |
| `out/nova_payload.sym` | payload 符号表 | `build.sh:58` |
| `out/test/*` | 同上 + `-DNOVA_TEST`（保留 26 个测试入口 + 截图工具） | `build.sh:8,44,47` |
| `out/card/GX80LDR.BIN` | 568 B 卡片分发器 | `port13/README.md:16` |
| `out/card/NOVA12.BIN`/`NOVA13.BIN` | 两版本 payload | `build.sh:71` |
| `out/v13/V13_REWRITE.tsv` | 每条改写的日志（file/line/old/new/kind/confidence/evidence） | `mkv13.py:93-96` |

---

## 2. 固件依赖面清单

### 2.1 `sdk/gx80.h` 的入口（15 个符号）

`FW(ret,name,addr,...)` 宏展开成 `static ret (*const name)(...) = (ret(*)(...))((addr)|1)`（`gx80.h:5`）——**bit0 = Thumb 标志**，这是全项目地址 literal 的通用约定；`extract_addrs.py:74` 的 `CALL` 正则专门抓 `| 1` 形态。`[O]`

| # | 名字 | 地址 | 签名 | 用途 / 备注 | 行 |
|---|---|---|---|---|---|
| 1 | `fs_open` | `0x31777c` | `int(fs_file*, const char*, int mode, int access)` | 读 `(2,0)`，写/建 `(1,1)`；0=ok。`fs_file` 是 0x20 字节不透明对象 | `gx80.h:4,6` |
| 2 | `fs_read` | `0x317888` | `int(fs_file*, void*, u32)` | 返回字节数或 `0x8000xxxx` 错误 | `gx80.h:7` |
| 3 | `fs_write` | `0x3178c6` | `int(fs_file*, const void*, u32)` | | `gx80.h:8` |
| 4 | `fs_close` | `0x31787a` | `int(fs_file*)` | | `gx80.h:9` |
| 5 | `os_sleep_ms` | `0x2e53c` | `void(u32)` | **与 `dly_tsk` 同一函数**（`gx80.h:18` 注释） | `gx80.h:10` |
| 6 | `indicator_set` | `0x243c2e` | `void(int id, int state)` | 启动更新器闪的 id=0/3 | `gx80.h:11` |
| 7 | `acre_tsk` | `0x2cc70` | `int(const T_CTSK*)` | µITRON 建任务；pri 1..511，stksz ≥ 200，`stk=NULL` 由内核分配 | `gx80.h:15-17` |
| 8 | `dly_tsk` | `0x2e53c` | `int(u32 ticks)` | | `gx80.h:18` |
| 9 | `sys_ticks` | `0x325e8` | `u32(void)` | 内核 tick（**当毫秒用**，`p_ticks` 直接返回它，`fw.c:47`） | `gx80.h:19` |
| 10 | `get_pri` | `0x2e680` | `int(int tskid, int *pri)` | tskid 0 = 自己 | `gx80.h:20` |
| 11 | `chg_pri` | `0x2ce18` | `int(int tskid, int pri)` | | `gx80.h:21` |
| 12 | `dcache_clean` | `0x43413c` | `void(void*, u32)` | **ARM 模式**例程 | `gx80.h:23` |
| 13 | `icache_invalidate_all` | `0x434250` | `void(void)` | ARM 模式；注释说只覆盖调用核（`fw.c:78-80`），所以 NOVA 另写 `nv_icache_all` 做 inner-shareable 全核失效 | `gx80.h:24`、`tramp.S:39-47` |
| 14 | `irq_lock` | `0x31ccc` | `u32(void)` | ARM；返回旧 CPSR | `gx80.h:26` |
| 15 | `irq_restore` | `0x31d60` | `void(u32)` | ARM | `gx80.h:27` |

**sdk 之外、但同样是固件入口的**（散在源码里，`gx80.h` 没收）：

| 名字 | 地址 | 出处 | 备注 |
|---|---|---|---|
| `fs_remove` | `0x2da8a6` | `fw.c:128` | 直接 `\|1` 调用 |
| `fs_seek` | `0x317902` | `fw.c:132-137,143` | `s64(fs_file*, int, s64 off, int whence)` |
| `ref_mpl` | `0x33c68` | `fw.c:150,158` | 变量池 3 查询 `{wtskid, fmplsz, fblksz}` |
| `pget_mpl` | `0x2ea1c` | `fw.c:150,161` | 从不阻塞 |
| `rel_mpl` | `0x2f244` | `fw.c:150,164` | |
| `memmode_get` 的等价读 | `0x03c5b1f4`（RAM 字，非函数） | `fw.c:287,440` | `==0x18` = 录制模式的实时取景 |
| UI 消息 | `msg_recv 0x2b903e` / `msg_send 0x2b8f1c` | `native.c:41-42` | |
| 键扫描原函数 | `0x164f82` | `fw.c:27`、`tramp.S:18` | |
| touch 原函数 | `0x3700f6` | `fw.c:316`、`tramp.S:74` | |
| IP 寄存器镜像查询 | `0xf7024` | `fw.c:276`、`tramp.S:29` | |
| UI 重绘请求 | `0x2bd114` | `fw.c:26` | |
| 曝光/画质 setter | `EC 0x366338` / `QID 0x36c134` | `expo.c:21-22` | 必须在 UI 任务里跑（`p_ui_call`） |
| 风格 setter | `0x392078` | `native.c:142` | |
| 画质列表 / 设定 | `0x1d2100c` / `0x36c134` | `feat.c:223-224` | |
| EGL 同步 | `0x98b31f` | `disp.c:27`、`hud.c:24` | postboot1 |
| 锁 0x13 获取/释放 | `0x2b5781` / `0x2b5b21` | `disp.c:23-24` | |
| 平面源设置 | `0xd027a` | `disp.c:22` | postboot1 |
| MF Assist 五件套 | `0x21795e` `0x292cb2` `0x292bdc` `0x292b34` `0x292e6e` `0x28cb02` | `g9_afscope.c:4-9` | |
| HDMI / VFmt | `0x36b1a6` `0x2b6bee` 等 | `usbcam.h:231,245` | |
| 自定义设定搬运 | `0xc2978`…`0x2b20b8` | `g9_camset.c:6-14` | |

`[O]` 全部逐行可查。

### 2.2 硬编码固件地址 literal 的总量与分布

`extract_addrs.py` 的扫描面（`extract_addrs.py:200-221`）`[O]`：

- `src/*.{c,h,S,inc}`（全部 84 个）
- `sdk/gx80.h`（找不到则 `../loader/sdk/gx80.h`，或 `sdk_gx80.h`）
- `emu.py`
- `test/`、`host/`、`tools/` **递归** `.py/.c/.h/.inc`，但**跳过** `__pycache__` 与路径含 `port13` 的目录（`extract_addrs.py:213`——工具自身不算 NOVA 源码）
- **明确 SKIP**：`src/fwid.h`、`src/fwdisp.c`、`fwdisp.ld`、`test/fw/*`（"version-independent by design"，`extract_addrs.py:219-221`）

#### 2.2.1 权威口径：`addrmap_v12_v13.tsv`

`mkmap.py` 生成（`port13/README.md:38`）。`wc -l` = **918 行**，即 **917 条地址**（首行是表头 `v12 kind v13 delta confidence region bytes_v12 bytes_v13 bytes_same orig_checks_in_source users evidence`，12 列）`[O]`。

| 维度 | 分布 | 说明 |
|---|---|---|
| confidence | `high` 917 / 其他 0 | 该表只收 `high`；`REFUSE`/`medium` 的地址**根本进不了表**（`mkv13.py:44-45` 会拒绝）`[O]` |
| **region** | `ram` 423、`program_code` 261、`program_data` 117、`postboot1` 59、`settings_ram` 43、`postboot2` 14 | `[D]` `awk` 统计 |
| **kind**（一地址可多标签，`|` 连接） | `table` 456、`ref` 152、`call` 135、`ram` 121、**`patch` 81**、`fninfo` 45、`settings` 38 | `[D]` 拆分统计；合计 1028 > 917 因多标签 |
| `bytes_same` | `same` 404 / `DIFF` 47 / 空 466 | 空 = 该地址在镜像外（RAM / 无字节可读）`[O]` |
| `orig_checks_in_source` 非空 | **122 行** | 即 122 个地址的"原字节"被源码硬编码校验 `[D]` |
| delta（v1.3−v1.2） | `+0x0` 582、`+0x100` 109、`+0xac` 74、`+0xfc` 45、`+0x80` 34、`+0xe0` 15、`−0x8` 12、`+0x8` 11、`+0x108` 11、… | `[D]` v1.3 是分段平移，见 §6.2 |
| users（引用文件，取前 40） | `src/natmenu_table.inc` 392、`emu.py` 230、`test/video/emu_video.py` 100、`src/pstyle.c` 89、`src/native.c` 70、`test/disp/emu_disp.py` 51、`test/video/senslog_emu.py` 44、`test/hud/emu_hud.py` 44、`src/natmenu.c` 40、`src/expo.c` 40、`src/disp.c` 39、`src/g9_camset.c` 30、`src/gx80_state.h` 27、`src/fw.c` 26、`sdk/gx80.h` 15 … | `[D]` |

> **重要**：`natmenu_table.inc`（58 KB 生成表）一个文件就占 392 条（占全表 43%）。它把**整个原生菜单模型**按 v1.2 地址写死（`DEVELOPERS.md:186`）。GX9 的菜单结构不同 → 这张表整体作废，不能用"改地址"方式修。见 §8。

#### 2.2.2 独立复算（我的观测，用于交叉校验）

我按 `extract_addrs.py` 的 `region()`（`:78-90`）、`HEX` 正则（`:73`）、`strip()`（`:37-63`）、`collect()`（`:200-225`）规则用 Python 重跑了一遍同样扫描面：

| 指标 | 我的结果 | 说明 |
|---|---|---|
| 扫描文件 | **114** | 已正确剔除 `src/fwid.h`、`src/fwdisp.c`、`fwdisp.ld`、`test/fw/*`（`extract_addrs.py:220-221`）`[O]` |
| 落在"固件地址可能区间"的 literal 命中 | **2480** | 含之后会被判为常量的 `[D]` |
| 其中唯一值 | **1255** | 比 917 多 338，差值 = 被 `NONADDR`/上下文规则否掉的常量（magic `0x41564f4e`、`0x40000000`、颜色、ISO×100 等）`[D]` |
| 按 region 的唯一值 | `ram` 426、`program_code` 310、`mmio` 184、`program_data` 131、`postboot1` 63、`settings_ram` 58、`nova_own` 33、`postboot2` 33、`ram_uncached` 15、**`postboot5` 2** | `[D]` |
| literal 命中 top 文件 | `src/natmenu_table.inc` 403、`emu.py` 359、`test/video/emu_video.py` 134、`test/boot/emu_warm.py` 120、`src/pstyle.c` 118、`test/hud/emu_hud.py` 108、`src/native.c` 82、`test/disp/emu_disp.py` 76 | `[D]` |

复算命令（已随交付）：`cd nova-gx9/repo/developer && python ../../reports/appendix_census.py`。

**结论**：917 是"经过分类、确认是真地址"的口径；1255 是"原始字面量"的口径。两个数都对，取决于问什么。施工时以 **917** 为准（工具链以它为准），做风险盘点时用 1255（因为漏分类的常量会变成误改）。`[D]`

#### 2.2.3 region 分类规则（GX9 需要原样照搬）

`extract_addrs.py:78-90` `[O]`：

```
0x7dd2dc..0x920000 或 0x3cac8..0x40000  → nova_own   （NOVA 自己 + loader 低 RAM）
0x40000..0x56000                        → settings_ram（相机设置/EEPROM 镜像）
0x20000..0x437000                       → program_code
0x437000..0x920000                      → program_data
0x920000..0xd20000                      → postboot1
0xd20000..0x1360000                     → postboot2
0x1360000..0x1520000                    → postboot5
0x1c00000..0x8000000                    → ram          （全局变量/帧缓冲）
0x10000000..0x18000000                  → ram_uncached （+0x10000000 别名，usbcam 走这条）
>=0x40000000                            → mmio
```

**`osdover` 的坑（必须记住）**：`osdover.plaintext.bin` 在 `0x41000000`（`emu.py:372` 的 `src - 0x41000000` 反推）`[D]`。它在 `region()` 里落到 **`mmio`**（≥0x40000000），于是被无条件判为 `noaddr`（`extract_addrs.py:121`）——**永远不会被重定位、也永远不会被要求分类**。`[O]`

> 移植风险（已在 GX9 上确认为真实）：GX9 的 `osdover` 段在 **`0x1e00000`**（`reports/gx9_toc.json`，见 §4.6），落在 `region()` 的 `0x1c00000..0x8000000` → 被判成 **`ram`**（`extract_addrs.py:87,136`），于是会被当成"可重定位的 RAM 全局"**主动改写**。GX9 适配必须**显式增加 `osdover` / `osddata` 两个区**，并把 RAM 区间从 `0x1c00000` 起到 `0x2fa0000` 的后半段让出来。这是 `extract_addrs.py` 现在的一个真实盲点，不是我的假设。

### 2.3 地址的角色分解（施工分级）

| 角色 | 数量 | 移植动作 | 出处 |
|---|---|---|---|
| **被调用的固件函数**（`call`/`fninfo`） | 135 + 45 | 必须逐条找到 GX9 等价函数并校验"函数体指纹"（prologue / 参数寄存器 / 被调集合） | `static_checks.py:8,153-171` |
| **执行重定向 hook 站点** | 19 | 最脆，见 §3.3 | §3.3 |
| **指令形态替换站点** | 6 | 必须确认 GX9 同一位置的指令**语义与编码形态**一致 | `static_checks.py:214-226` |
| **数据/表地址** | 456 `table` + 21 program_data unhook | 校验邻域字节（−64..+256）一致；表长度/终止符语义要人看 | `static_checks.py:200-213` |
| **RAM 全局** | 423 `ram` + 43 `settings_ram` | 靠"字面量配对"或 layout 模型；**GX9 没有 v1.3 那样的平移证据，只能靠结构指纹** | `fwreloc.py:238-268` |
| **指针字 literal 池**（`MENU_REF_CODE`、`QL_REF_CODE`、`DESC_REF`） | 8+6+40 | 用 `p_code_patch` 改字（因为 I-cache 要失效），不是 `p_poke` | `native.c:150,169`、`feat.c:225,239` |
| **栈** | 0 个固件地址 | NOVA 的栈在自己的 BSS：`nova_stack[0x6000]`（24 KiB）`fw.c:570`，随任务创建传入（`fw.c:607`）；固件任务栈由内核分配（`gx80.h:17` 注释 `stk NULL = kernel allocates`）。任务 TCB 表按 `0x01d004b4 + (id-1)*0x144` 定位，`id ≤ 219`（`fw.c:575,610`）——**这两个常量是硬编码的固件数据结构布局，GX9 必查** | `[O]` |

---

## 3. hook / patch 机制

### 3.1 `p_code_patch` 的写契约

`fw.c:82-91` `[O]`：

```c
void p_code_patch(u32 addr, const u8 *b, u32 n) {
    nj_note(addr, b, n, 1);                       // 1. 先记账（原字节 ← 从现场读）
    u32 irq = irq_lock();                         // 2. 关中断（ARM 例程 0x31ccc）
    if (n==4 && !(addr&3)) nv_store32(...);       //    4 字节对齐 → 一次 32 位 store
    else if (n==4 && !(addr&1)) { 高半字先写; 低半字后写; }   // 2 对齐 → 两个半字，先高
    else for (i) byte 写;
    irq_restore(irq);
    dcache_clean(addr & ~0x3f, 0x80);             // 3. 清整整 2 条 cache line
    nv_icache_all();                              // 4. ICIALLUIS + BPIALLIS（全核）
}
```

四条纪律，逐条都要在 GX9 保留：
1. **`nj_note` 必须在写之前**：journal 记的是"写之前现场的原字节"，`nj_note` 内部直接 `((volatile u8*)a)[k]` 读（`fw.c:70`）`[O]`
2. **关中断**：用固件自己的 `irq_lock/irq_restore`（`0x31ccc`/`0x31d60`）而非 NOVA 自己实现 `[O]`
3. **对齐策略**：`-mno-unaligned-access` + 可能开启对齐异常 → 2 对齐站点必须拆半字（`fw.c:87` 注释）`[O]`
4. **每条 patch 必须落在一条 64 B cache line 内**：`dcache_clean(addr & ~0x3f, 0x80)` 只覆盖 2 行；跨行会留下半个旧指令。`feat.c:192-194` 明说 `0xbe23e` 跨两行所以**只改 `0xbe240` 不碰函数头** `[O]`

### 3.2 指令编码（BL / B.W 的三种现场生成）

NOVA **不链接进固件**，所以跳转目标要现场算：

| 位置 | 形态 | 代码 |
|---|---|---|
| `fw.c:249-253` | 从 `KEY_SITE` 到 `&key_tramp` 的 **BL**（`0xf000/0xd000`） | 手算 S/I1/I2/J1/J2 |
| `fw.c:279-282` | `ip_tramp` 的 BL（同一套公式，硬编码到 `p_ip_hook`） | 同上 |
| `disp.c:93` `enc_b(at,to,link,out)` | 通用 **B.W(link=0) / BL(link=1)**，`link` 只改第二半字的 `0xd000`↔`0x9000` | 4 处站点共用 |
| `native.c:12-21` `enc_branch` | 同上，范围检查 `-0x1000000..0xfffffe` | UI/Fn/Setup |
| `expo.c:514-522` `enc_bw` | 只有 B.W（T4） | Synchro Scan |
| `pstyle.c:322-331` `enc_bw` | 只有 B.W | 风格名/图标 |
| `g9_ae.c:26-36` `enc_b` | 通用 | EC hook + 自建 trampoline |
| `g9grain.c:193-202` / `grain.c:105-115` `bl_enc` | 只有 BL | 颗粒 |

`[O]` 六份**各自独立实现**的编码器（重复代码），公式一致：`off = (to & ~1) - (at + 4)`，`h1 = 0xf000|(S<<10)|((off>>12)&0x3ff)`，`h2 = (link?0xd000:0x9000)|(~(I1^S)&1)<<13|(~(I2^S)&1)<<11|((off>>1)&0x7ff)`。**范围限制 ±16 MiB**——GX9 若把 NOVA 放在离固件更远的地方就会 out of range，`static_checks.py:147` 专门检查这一点 `[O]`。

### 3.3 被 patch 的固件地址 —— 19 个执行重定向 hook（最脆）

下表地址均为 **v1.2**，形态按"改写后变成什么"分类。

| # | 地址 | 区块 | 被替换的原字节 | 形态 | 目标（NOVA 内） | 何时装 | 出处 |
|---|---|---|---|---|---|---|---|
| 1 | `0x1651da` | program_code | `ff f7 d2 fe` (`bl 0x164f82`) | **BL → TRAMP** | `key_tramp`（调原函数后 `bl key_after`） | **总是**（bring-up 第二步） | `fw.c:25,245-255`；`tramp.S:5-19`；`fw.c:458` |
| 2 | `0x964408` | postboot1 | `40 4a 70 b5` (`ldr r2,[pc,#0x100]`+`push`) | **B.W → 跳板** | `disp_swap_tramp`（换页漏斗，NOVA 独占屏幕的支点） | 首次需要拥有屏幕 | `disp.c:11-14,319-332` |
| 3 | `0x2b583c` | program_code | `02 f7 b1 fd` (`bl 0x1b83a2`) | **BL → 钩子** | `disp_vis_hook`（平面可见性施加器） | 同上 | `disp.c:15-16,319-332` |
| 4 | `0x970f78` | postboot1 | `5f f7 7f d9` (`bl 0xd027a`) | **BL → 跳板** | `disp_src_tramp0` | 同上 | `disp.c:18,20,320-331` |
| 5 | `0x97249c` | postboot1 | `5d f7 ed de` (`bl 0xd027a`) | **BL → 跳板** | `disp_src_tramp1` | 同上 | `disp.c:19,21,320-331` |
| 6 | `0xe6842` | program_code | `10 f0 ef fb` (`bl 0xf7024`) | **BL → TRAMP**（**站点非 4 字节对齐**，按半字读） | `ip_tramp`（图像寄存器镜像推送点） | Live LUT / 色调 / WB 开启时 | `fw.c:274-285`；`tramp.S:21-32` |
| 7 | `0x182408` | program_code | `ed f1 75 fe` (`bl 0x3700f6`) | **BL → TRAMP** | `touch_tramp`（task 14） | 触摸选项开 | `fw.c:314-325`；`tramp.S:66-77` |
| 8 | `0xa355c` | program_code | `15 f2 6f fd` (`bl 0x2b903e`) | **BL → 钩子** | `nv_ui_recv`（UI 消息循环；NOVA 借它跑"UI 任务里的活"） | 首次用 `p_ui_call` | `native.c:36-49,83-94` |
| 9 | `0x217e3a` | program_code | `70 b5 01 24` (`push`+`movs`) | **B.W → 跳板** | `nv_fn_tramp`（Fn 执行器） | Fn 按钮选项开 | `native.c:224-291`（`FN_SITE` `:224`，`FN_ORIG` `:228`） |
| 10 | `0x232082` | program_code | `86 f1 92 f8` | **BL → 钩子** | `nv_setup_entry` | 首次 | `native.c:315-341` |
| 11 | `0x28498e` | program_code | `10 b5 0c 46` (`push{r4,lr}`+`mov r4,r1`) | **B.W → 跳板**（4 字节整体替换，含被顶掉的两条指令语义） | `sscan_entry` | Synchro Scan 开 | `expo.c:477-537` |
| 12 | `0xa2ff2c` | postboot1 | `30 b5 4f f6` | **B.W → 跳板** | `pstyle_tr2`（风格名查表） | Cinelike 进原生菜单 | `pstyle.c:284-292,334-347` |
| 13 | `0xa324d8` | postboot1 | `70 b5 06 46` | **B.W → 跳板** | `pstyle_tr3`（风格图标查表） | 同上 | `pstyle.c:285-287,337` |
| 14 | `0x95d144` | postboot1 | `2d e9 ff 4f` (`push.w {r0-r11,lr}`) | **B.W → 替换**（**顶掉一条真实指令**，trampoline 里手工重放） | `t2_dcw_path`（DCW 字形路径） | 主题等级 4 | `theme2.c:166-169,192-195,268-283` |
| 15 | `0x93d5c4` | postboot1 | `2d e9 f0 4f` (`push.w {r4-r11,lr}`) | 同上 | `t2_dcw_measure` | 同上 | `theme2.c:167,169,194-195` |
| 16 | `0x130904` | program_code | `70 b5 05 46` | **B.W → 钩子 + 自建 trampoline**（NOVA 内存里的 `g_tramp[4]` 放被顶掉的 4 字节 + `b.w 0x130908`） | `g9_ae_ec_hook` | 测光补偿 ≠ 0 | `g9_ae.c:11,19,80-86,123-125` |
| 17 | `0xe3b52` | program_code | `ff f7 3e fb` | **BL → 钩子** | `nova_g9_blend`（细颗粒混合） | Lumix grain 开 | `g9grain.c:127-129,204-222` |
| 18 | `0x126694` | program_code | `d7 e9 1e 12` | **BL → stub** | `grain_stub_a`（开发请求构造器 A） | Grain ≠ Off | `grain.c:21,25,168-186` |
| 19 | `0x24a324` | program_code | `d8 e9 1e 10` | **BL → stub** | `grain_stub_b` | 同上 | `grain.c:22,26,168-186` |

> 注意 #14/#15：`push.w` 被 B.W 顶掉后，`orig_path`/`orig_measure` 用 **naked 函数 + 内联 asm** 手工重放那一条 push，再 `ldr.w pc` 跳到 `原地址+5`（`theme2.c:192-195`）。这是"跳板"里最脆的形态：**偏移 +5 是 Thumb 指令长度硬编码**，GX9 若那条指令不是 4 字节就全错。

### 3.4 指令形态替换（6 个，不跳转）

| # | 地址 | 原字节 → 新字节 | 语义 | 出处 |
|---|---|---|---|---|
| 1 | `0xbe240` | `ff f7 f5 ff` → `00 20 10 bd` | `bl <limit check>` → `movs r0,#0; pop {r4,pc}`，去掉 29:59 限制。**故意不碰 `0xbe23e`**（跨 cache line） | `feat.c:192-201` |
| 2 | `0x12f9f2` | `bc f8 76 50` → `00 25 00 bf` | `ldrh.w r5,[ip,#0x76]` → `movs r5,#0; nop`（忽略 1/f 焦距偏移） | `g9_ae.c:9,16,18,131` |
| 3 | `0x145876` | `40 f2 00 58` → 动态 `movw r8,#imm` | 影片 Auto-ISO 上限 | `g9_ae.c:10,17,132` |
| 4 | `0x21a090` | `f6 48 40 78` → `01 20 70 47` | "HDMI 接入？" → `movs r0,#1; bx lr` | `usbcam.c:251` |
| 5 | `0x28d418` | `f0 b5 45 4c` → `08 20 70 47` | HDMI 格式选择器 → `movs r0,#8; bx lr` | `usbcam.c:257` |
| 6 | `0xe3762` | `b0 f8 ce 00` → 动态 | 颗粒尺寸立即数 | `grain.c:23,27,176` |

外加 `g9_ae.c` 的三张 **6 字节表项**（`0x467358` / `0x467368` / `0x4673bc`，`g9_ae.c:6-8,13-15`）—— `mksites.py:70` 为此专门补了 `+4` 第二窗口 `[O]`。

### 3.5 数据 / 表写入（`p_poke*` 与 patch 表）

| 来源 | 地址 | 说明 |
|---|---|---|
| `expo.c:49-50` `PE24` | `0x01037af4`、`0x01037af8`（postboot2） | 引擎 key 表行 `{0x79,44}` → 39（固件自带 4K24.00p 模式） |
| `expo.c:53-55` `PA` | `0x01d792b0`（RAM） | |
| `expo.c:59-63` `PT8` | `0x006ba41e`、`0x006ba420`、`0x006ba306`、`0x006ba3c8`（program_data） | 24.000 重定时 |
| `expo.c:68-81` `PFW` | `0x00280a00`(code) + `0x6b5a28…0x6ba8d8`（12 个 data） | 全宽 24p：LVM 35 + 时序行 21 + sensor drive id |
| `theme2_layout.inc:3-20` `LAYOUT[18]` | `0x215f34…0x215fc8`(5, code)、`0xa58720…0xa5cd10`(13, postboot1) | 行高/页行数/滚动条/黑底，每个词都带 `stock` 与 `mine`，应用前**全量校验**（`theme2.c:308-322`） |
| `opengate.c:29-34` `GC[4]` | `0x32b508`、`0x36bc7a`、`0xfa7fa`、`0x2d734a` | 4:3 24p 开门 |
| `opengate.c:35-38` `G23[2]` | `0x01037c44`、`0x01037c48` | 23.976 引擎模式 41→46 |
| `opengate.c:40-43` `FH_ADDR[6]` | `0x1091fa`、`0x109200`、`0x10920a`、`0x109216`、`0xf97a4`、`0xf98dc` | sensör 窗口 + 采集请求（`movw` 立即数） |
| `native.c:144-148` `DESC_REF[40]` | `0x61b888…0x61f4c0` | 风格描述符 +0x48 全量 40 处 |
| `native.c:150` `MENU_REF_CODE[8]` | `0x20828c 0x2086a0 0x3870c8 0x38905c 0x3a140c 0x3a1a44 0x3bc064 0x3c4480` | 指向菜单值表的 literal |
| `native.c:152` `MENU_REF_DATA[5]` | `0x1d22580…0x1d245c8` | |
| `feat.c:225` `QL_REF_CODE[6]` | `0x209fa0 0x20a3a8 0x20a7e8 0x232db4 0x3a1404 0x3bc074` | 画质列表引用 |
| `feat.c:226` `QL_REF_DATA[5]` | `0x1d24320…0x1d28440` | |
| `feat.c:332-336` `QV_CMP/LIT0/LIT1` | `0x3677f0`、`0x367b78`、`0x367b7c` | |
| `pstyle.c:290-292` `TAB2/TAB3` | 9 个 postboot1 表地址 | 只**读**不改，用于识别"这是哪张风格表" |

`[O]` 全部逐行可查。`opengate.c:65` 还有一个特例：窗口等于 4592×3448 时**恢复原字节**而不是写新值。

### 3.6 原字节校验（`orig_checks`）怎么存

三层，必须分清：

**第一层：源码里的 `static const u8 ORIG[...]`**
每个站点一个常量，长度 = patch 长度（4 或 6 字节）。例：
- `disp.c:14,16,20,21` → `SWAP_ORIG / VIS_ORIG / SRC_ORIG0 / SRC_ORIG1`
- `native.c:228` `FN_ORIG`、`fw.c:276` `ORIG`（IP）、`fw.c:316` `ORIG`（touch）
- `theme2.c:168-169` 用 **u32 常量**而不是数组（`ORIG_PATH_W`/`ORIG_MEAS_W`）
- `g9_ae.c:13-19` 六组
- `opengate.c:42` `FH_ORIG[6][4]`
- `expo.c:488`、`feat.c:195`、`grain.c:25-27`、`g9grain.c:129`、`pstyle.c:286-287`、`usbcam.c:251,257`

**第二层：这些常量在 `addrmap` 的 `orig_checks_in_source` 列里被工具识别**
122 个地址有该列 `[D]`。`extract_addrs.find_encodings()`（`:143-198`）做两件事：
1. 找 `{0x..,0x..}` 字节数组，内容 == `R.bytes12(该文件某 patch 地址, len)` → 标 `enc:bytes`
2. 找同一行/同一宏名下的 16/32 位字，值 == `R.bytes12(site, 4|2)` → 标 `enc:4` / `enc:2`

`[O]`

**第三层：`unhook_tab.inc` 的静态表**
`UNHOOK_O[68]` 存每个站点**写之前的原字**，`UNHOOK_A3` 存 24 位地址（左移 1，保证偶数），`UNHOOK_D13` 存 v1.3 地址增量/4，`UNHOOK_X13` 存 5 个"原字本身也变"的例外（`unhook_tab.inc:6-11`）`[O]`。

**第四层：运行期 journal**
`NJ_AT = 0x0090a800`，`NJ_END = 0x0090ff00`，`NJ_MAGIC = 0x314a564e`('NVJ1')，每条 24 字节 `{addr,len,code,orig[8],mine[8]}`，容量 `#define NJ_CAP ((NJ_END - NJ_AT - 32u) / 24u)` = `(22272-32)/24` = **926 条**（`unhook.h:21-30`；上游注释写 927，与宏的实际整数结果差 1，属注释近似）`[O]`。还兼容三个旧位置 `0x90a000`/`0x906000`/`0x90e000`（`unhook.h:25-26,98-100`）。

### 3.7 失败回退（三道闸）

**闸 1 —— 安装前校验，拒绝写**
每个 `*_install()` 先比对原字节，任一不符就返回负错误码、**一个字节都不写**：
- `disp_install` 返回 `-1..-7`（`disp.c:315-334`，并额外校验 `SWAP_SITE+0x104` 的 literal、`0x972e68`、`0x972e5a`、`0x98b31e`、`rec_of(SCR_LCD)`）
- `native.c` 的 `-1`（非预期 BL）/ `-2`（编码越界）
- `g9_ae_init` → `G9P_ERR_VERSION`（`g9_ae.c:78-79`）
- `theme2` 用两趟：第一趟**只验证**，第二趟才写（`theme2.c:308-322`；`apply_words` 注释"verify all first"）
- `opengate` `og_match` 逐字节（`opengate.c:26`）

**闸 2 —— 热重启回滚 `uh_run()`**
上电开关**不清 RAM**（`unhook.h:4-7`）`[O]`。所以下一次 load 之前必须把固件还原，否则旧 patch 仍指向已被覆盖的 NOVA 代码 → 崩。
`uh_run(fw)` 顺序（`unhook.h:94-113`）：
1. 回放 `NJ_AT` 的 journal，**从新到旧**；每条只在"现场 == `mine`"时才写 `orig`（`unhook.h:81-90`）
2. 回放 4 个旧位置（`0x90a000`/`0x906000`/`0x904000`/`0x90e000`）
3. 遍历静态表 `UNHOOK_N`，`site = 2*UNHOOK_A3[3i..]`（v1.3 时 `+4*UNHOOK_D13[i]`），原字 `UNHOOK_O[i]`（v1.3 例外查 `UNHOOK_X13`）；postboot 区只在"明显是 NOVA 的 hook"时才动（`unhook.h:108` 的 `uh_nova` + `uh_target` 判定）

入口处：`int uh = fw == NOVA_FW ? uh_run(fw) : 0;`（`fw.c:595`）；分发器处：`if (uh_run(fw) < 0) return 1;`（`fwdisp.c:71`）`[O]`。

**闸 3 —— 崩溃兜底**
"没有一个 hook 内部崩溃能返回"：`ENGINEERING-NOTES.md:411` 明说"a fault inside any hook restarts the camera (loader3 resets on aborts)；remove the battery to clear RAM" `[O]`。另有反启动死循环：`a:\NOVA.RUN` 写 `starting\n`/`ready\n`/`skipped\n`，上次没到 `ready` 就跳过这次启动（`fw.c:430-437,483-490`）`[O]`。

**闸 4（半）—— 活任务检测**
卡被拔出再插入时 loader 会**再次覆盖** payload 头部，`nova_entry` 靠 `nova_loadmark == 0x44414f4c`('LOAD') 判"刚被拷贝"、靠 `task_alive()` 判"我的任务还活着"决定是否直接 `return 1` 什么都不做（`fw.c:572-586`）`[O]`。

---

## 4. NOVA 自己占用的内存

### 4.1 链接与固定地址

| 区域 | 地址 | 说明 | 出处 |
|---|---|---|---|
| `NOVA.BIN` 基址 | `0x80c000` | "SD monitor 之后"，`_end` 必须 < `0x910000` | `build.sh:2,18`、`ENGINEERING-NOTES.md:378` |
| payload 基址 | `0x800000` | GXLD 头在 `+0`，入口 `+8`（`0x800009`） | `nova_payload.ld:4-6`、`fwdisp.c:6,83` |
| SD monitor | `0x800000..0x80c000` | loader 的监视器占 48 KiB | `ENGINEERING-NOTES.md:278` |
| **FAR**（NOLOAD） | `0x7dd300..0x800000` | 139.25 KiB；theme2 池 120 KiB + LUT 工作表 | `nova.ld:15`、`ENGINEERING-NOTES.md:177,258-263` |
| 镜像上界 | `0x910000` | 硬断言，超了链接就失败 | `nova.ld:13` |
| journal | `0x90a800..0x90ff00` | `NJ_CAP` = **926 条**（注释写 927） | `unhook.h:21-30` |
| 分发器 stub | `0x90ff00..0x90fff0` | ≤ 0xc0 + 参数 | `fwdisp.c:25-27` |
| PC 工具暂存 | `0x910000..0x920000` | NOVA 不能用 | `nova.ld:13`、`static_checks.py:228` |
| postboot1 起 | `0x920000` | | `eng-notes:260` |

### 4.2 低 RAM 区（`0x3c000..0x40000` 与 `0x3f000`）

| 地址 | 内容 | 出处 |
|---|---|---|
| `0x3cac8..0x40000` | `extract_addrs.region()` 判为 **`nova_own`** —— 即"loader / PC 邮箱块"，不是固件数据 | `extract_addrs.py:80` |
| **`0x3f000`** | **SD loader v6 自身被载入的位置**（`blob_addr: 258048` = `0x3f000`，`load_addr: 0x800000`，`max_len: 0x100000`） | `installer/project/loader/loader_v6_final.json` |
| `0x3f100` | `loader_status`（`{open_rc, bytes_read, ret, tries, user[4]}`） | `gx80.h:12` |
| `0x3f140` | NOVA payload 独立运行时写 `0x4d4f4f44`('DOOM') 标记 + 清 `0x3f140..0x3f1c0` | `fw.c:601` |
| `0x3f180` | USB mailbox（`struct mailbox`） | `fw.c:402` |
| `0x3f1c0` | 上述清零区结束 | `fw.c:601` |
| `0x3f000..0x3f1c0` | emu 里也算 NOVA-own（写不算违规，`emu_fwcheck.py:83`） | `emu_fwcheck.py:83` |

`[O]` 这张表说明：**`0x3f000` 那块是 loader 的地盘，不是空闲内存**。GX9 要么有等价的 loader 装载点，要么整条 SD 启动路线不成立。

### 4.3 NOVA 自己的大块内存（BSS，不占镜像）

| 项 | 大小 | 出处 |
|---|---|---|
| `band[SCR_W*BAND_H]` 菜单带状缓冲 | 720×48×4 = **138,240 B = 135 KiB**（源码注释写 "138 KiB"，是取整；HUD 文档里 "band buffer 138 KiB" 同源） | `fw.c:354`、`plat.h:4-5`、`fw.c:24` |
| `nova_stack` | **24 KiB**（曾是 32；实测最深 7.3 KiB） | `fw.c:570` |
| HUD sprites | 71.75 KiB | `ENGINEERING-NOTES.md:406` |
| theme2 journal | 1024 条 × 16 B = 16 KiB | `ENGINEERING-NOTES.md:181` |
| 颗粒 ring | 8.3 KiB | `ENGINEERING-NOTES.md:179` |
| label slot 0 | 24 KiB | `ENGINEERING-NOTES.md:179` |
| camset / 文件 scratch | 6 + 6 KiB | `ENGINEERING-NOTES.md:179` |

Build 3 实测（`ENGINEERING-NOTES.md:174-183`）`[O]`：

| 区间 | 内容 | 大小 |
|---|---|---|
| `0x7dd300..0x7ff790` | FAR：theme2 池 + LUT | 137.1 / 139.25 KiB |
| `0x80c000..0x899338` | NOVA.BIN 正文 | 564.8 KiB |
| `0x899338..0x90425c` | NOVA BSS | 427.8 KiB |
| `0x90425c..0x910000` | **空闲 48,548 B = 47.4 KiB**（规则 ≥40 KiB） | |
| payload `_end` | `0x8f825c` | |

### 4.4 可用空洞（从固件视角）

- **`0x7dd300..0x800000`**：program 文件在 `0x7dd2dc` 结束，之后到 `0x920000` 全是 `0xFF`，固件从不引用（`ENGINEERING-NOTES.md:258-261`、`emu.py:42`）。这是 NOVA 的 FAR。
- **`0x90425c..0x910000`**：NOVA 自己没用完的尾部。
- **变量池 3**（仅菜单打开时租）：`0x02e2baa0` 起 `0x48400` B，实时取景时空约 `0x47d50`；`ref_mpl 0x33c68` / `pget_mpl 0x2ea1c` / `rel_mpl 0x2f244`，要求租后仍余 128 KiB（`fw.c:149-164`、`ENGINEERING-NOTES.md:264-270`）`[O]`
- **R1 arena `0x0c400000`**：webcam 144 KiB JPEG ring，仅内存模式 `0x18`（`ENGINEERING-NOTES.md:271`、`emu.py:44`）`[O]`
- **`0x1c000000`**：arena 的 uncached 别名，emu 里映射为同一块（`emu.py:44`）`[O]`

### 4.5 固件内存图（从源码注释与文档挖，逐条标出处）

| 区间 | 是什么 | 出处 | 等级 |
|---|---|---|---|
| `0x00020000` | **program 链接基址**（"program linked at 0x00020000"） | `gx80.h:1`、`fwreloc.py:29`(`BASE`) | `[O]` |
| `0x20000..0x437000` | program **code** | `fwreloc.py:29`(`CODE_END`) | `[O]` |
| `0x437000..0x7dd2c7` | program **data/rodata**；文件在 `0x7dd2c7` 结束（v1.3 是 `0x7dd3d7`） | `fwreloc.py:31,125`、`ENGINEERING-NOTES.md:258` | `[O]` |
| `0x40000..0x56000` | **settings RAM**（相机设置 + EEPROM 镜像；`U 0x40000` 与 `S 0x1f600c8` 的换算 `S+off ↔ U 0x40000+(off-0xe8)`） | `extract_addrs.py:81`、`gx80_state.h:33`、`g9_camset.c:14`(`U_BASE`) | `[O]` |
| `0x920000` | **postboot1** 基址 | `fwreloc.py:30`(`PB`) | `[O]` |
| `0xd20000` | **postboot2** 基址 | `fwreloc.py:30` | `[O]` |
| `0x1360000` | **postboot5** 基址 | `fwreloc.py:30` | `[O]` |
| `0x41000000` | **osdover** 基址（固件以这个基址交给 UI 读） | `emu.py:372` | `[D]` |
| `0x1c00000..0x8000000` | **RAM 全局/堆/帧缓冲**；`.data` 窗口 `0x1d20000..0x1dad000`（`RAM = 镜像地址 + 0x15af914`） | `fwreloc.py:233,255-268` | `[O]` |
| `0x10000000..0x18000000` | **RAM uncached 别名**（+0x10000000；loader3 的 MMU 表如此映射） | `emu.py:36-38`、`fwreloc.py:234` | `[O]` |
| `0x01c00000..0x02000000` | **任务 TCB 数组**：`0x01d004b4 + (id-1)*0x144`，`id ≤ 219`，TCB[0]=`0x54485244`('THRD')，TCB+0xd8 = 任务入口 | `fw.c:575-576,610-612`、`unhook.h:67-72` | `[O]` |
| `0x01f600c8` | **S**：设置工作副本（`S2 = S - 0x3000 = 0x01f5d0c8`） | `gx80_state.h:34-35` | `[O]` |
| `0x01f562c0` | 最近一次 0x40 字节按键事件的 UI 侧副本 | `gx80_state.h:36` | `[O]` |
| `0x01fc88bc` | 原始键扫描结构（task 14，每 10 ms 重写） | `gx80_state.h:37`、`fw.c:587,473` | `[O]` |
| `0x01fc3bcc` | **触摸面板记录**（640×480 坐标系） | `fw.c:299` | `[O]` |
| `0x03c5b1f4` | 当前内存模式字（`0x18` = 录制模式实时取景） | `fw.c:287,440` | `[O]` |
| `0x03dc3058` | LCD 屏幕条目；`+0x2c` → surface 记录 `{+4 EGLSurface, +0xe idx, +0x10/+0x14 buffer}` | `disp.c:32`、`hud.c:18`、`ucam` `usbcam.h:229` | `[O]` |
| `0x03dc3090` | TV/HDMI 屏幕条目 | `disp.c:33`、`usbcam.h:243` | `[O]` |
| `0x03c0543c` | `s32`：-1 = 无 TV/HDMI | `disp.c:34`、`hud.c:20` | `[O]` |
| `0x03c05bf0` | swap 漏斗里被顶掉的 `ldr r2,[pc,#0x100]` 的 literal（=显示列表指针） | `disp.c:13,322` | `[O]` |
| `0x01d93640` | 寄存器 shadow：LCD 块 +0x120，UI 平面源地址（bus handle） | `disp.c:35`、`hud.c:19` | `[O]` |
| `0x01d6dbd4` / `0x01d6dba0` | 当前 app id / 屏幕 id（`0x1001` = 录制实时取景） | `hud.c:21-22`、`fw.c:338` | `[O]` |
| `0x03dfce90` | postboot1 绘制镜像（header + S2 副本） | `hud.c:28` | `[O]` |
| `0x03e213e0` | postboot2 数据：DCF 状态（文件号/文件夹号/盘符） | `g9_folder.c:4` | `[O]` |
| `0x7c05646c` | 显示输出块 MMIO（夜间模式） | `g9_night.c:21`、`emu.py:605` | `[O]` |
| `0x02e2baa0` | 内核变量池 3（`0x48400` B，postboot2 影片引擎所有） | `fw.c:149-151` | `[O]` |
| `0x0c400000` | R1 arena（webcam ring 144 KiB，模式 0x18） | `ENGINEERING-NOTES.md:271` | `[O]` |
| `0x04da:2370` | USB 服务接口 PID（区域解锁后才常开） | `docs/region-unlock.md`（`main` 文档） | `[O]` |

### 4.6 GX9 侧的段基址（**外部输入**，不是本任务的独立观测）

> ⚠️ **证据来源说明**：下表来自同一工作区的并行任务 T02 的产物 `reports/gx9_toc.json` + `fw/parse_upd.py`，**不是**我在本任务中独立复核的结果。我在本报告写作期间（01:47）它刚落地。**施工前必须用 T03 解出的明文逐条验证**（尤其是 `size` 是压缩尺寸还是装载尺寸）。我引用它，是因为它已经足以推翻几个关键假设。

`[O-外部]` 由 `reports/gx9_toc.json` 读出（36 个段；`summary: sections 36, encrypted 27, plaintext 9`）：

| 段 | `load_addr` | `size` | 装载区间 | 与 GX80 对比 |
|---|---|---|---|---|
| `loader1` | `0x00000000` | `0x1000` | `0x0..0x1000` | GX80 无此概念（loader 在 `0x3f000`） |
| `loader2` | `0x00001000` | `0x8000` | `0x1000..0x9000` | — |
| `loader3` | `0x00009000` | `0xa000` | `0x9000..0x13000` | — |
| **`program`** | **`0x00080000`** | `0x970000` | **`0x80000..0x9f0000`** | GX80 是 `0x20000`，镜像到 `0x7dd2c7` |
| `postboot1` | `0x00c40000` | `0x440000` | `0x c40000..0x1080000` | GX80 `0x920000` |
| `postboot2` | `0x01080000` | `0x740000` | `0x1080000..0x17c0000` | GX80 `0xd20000` |
| `postboot5` | `0x01800000` | `0x1c0000` | `0x1800000..0x19c0000` | GX80 `0x1360000` |
| **`osdover`** | **`0x01e00000`** | `0x860000` | `0x1e00000..0x2660000` | GX80 在 `0x41000000`（`emu.py:372`） |
| `osddata` | `0x02660000` | `0x940000` | `0x2660000..0x2fa0000` | GX80 无独立段 |
| `postboot3` / `postboot4` | `0x17c0000` / `0x17e0000` | 各 `0x20000` | — | GX80 只有 1/2/5 |
| `zimage` / `rootfs1` / `rootfs2` / `dtb` / `zboot` / `apu_boot` / `apu_inst` | `0x3200000` 起 | 共 ~21 MB | — | **GX80 完全没有**：GX9 里有一颗跑 Linux 的 APU |
| `focus_selec` | `0x4500000` | `0x2000000` | — | 无 |

**三条直接后果（这一节的真正价值）**：

1. **`NOVA` 现在的链接地址会压到 GX9 的 program 镜像上** `[D]`：GX9 program 是 `0x80000..0x9f0000`，而 `NOVA.BIN` 链在 `0x80c000`、payload 在 `0x800000`、FAR 在 `0x7dd300..0x800000` —— **三者全部落在 GX9 program 的代码段内部**。原样照搬 `nova.ld`/`nova_payload.ld` 会把固件代码覆盖掉，且载荷区正好是"固件正在执行的函数"。`linker` 断言（`nova.ld:13` 的 `_end ≤ 0x910000`）在 GX9 上**毫无意义**，因为 `0x910000` 也还在 program 里。**GX9 的 NOVA_BASE 必须整体重新选址**，候选只剩 program 末尾 `0x9f0000..0xc40000` 的 2.3 MB 空洞、或 `0x2fa0000` 之后（需确认是否真空闲）。
2. **`osdover` 在 GX9 会被 `extract_addrs` 判成 `ram`** `[D]`：`0x1e00000` 落在 `region()` 的 `0x1c00000..0x8000000` 区间（`extract_addrs.py:87`）→ `classify()` 给 `addr:ram`（`:136`）→ `mkv15.py` 会拿它当"可重定位的 RAM 全局"去改写。实际上它是 8.7 MB 的只读 UI 资源。**这是比 §2.2.3 里 `mmio` 更危险的误分类**（`mmio` 至少会被无条件下 `noaddr`，`ram` 则会被主动改写）。
3. **GX9 有 Linux APU 段（`zimage`/`rootfs1`/`rootfs2`/`dtb`/`apu_*`，共 ~21 MB）** `[O-外部]`：这说明 GX9 与 GX80 的 SoC 代际差距比"同一颗芯片换个编译"大得多。所有"裸写 MMIO / 直接操作显示块"的代码（`g9_night.c` 的 `0x7c05646c`、`disp.c` 的平面设置器 `0xd027a`、`hud.c` 的 `0x3dc3058` 屏幕条目）**都不能假设同构**。`未知`：这些段是否真的在 NOVA 运行时被映射。

> 换句话说：**§4.1~§4.5 那张 GX80 内存图对 GX9 只有"方法论"价值，没有一个地址能直接搬。** 这句话应该写在任何 GX9 施工计划的第一行。

---

## 5. 版本识别

### 5.1 机制（`src/fwid.h`）

```c
#define FWID_N 4
static const unsigned int FWID_ADDR[4] = { 0x000a0080, 0x000ac160, 0x000d0208, 0x000e2204 };   // fwid.h:20
static const unsigned int FWID_V12[4]  = { 0xfc36f0b4, 0xf939f209, 0xfafff0e8, 0xfa12f17b };   // fwid.h:21
static const unsigned int FWID_V13[4]  = { 0xfc32f0b4, 0xf98ff209, 0xfb45f0e8, 0xfa54f17b };   // fwid.h:22
static inline int fwid_detect(void) {
    int m12 = 1, m13 = 1;
    for (i<4) { w = 半字(FWID_ADDR[i]) | 半字(FWID_ADDR[i]+2)<<16;      // fwid.h:28  ← 半字读，容忍 2 对齐
                m12 &= w == FWID_V12[i]; m13 &= w == FWID_V13[i]; }
    return m12 ? 12 : m13 ? 13 : 0;                                      // fwid.h:31
}
```

`[O]`

**设计要点（每条都是移植时必须复制的前提）**：

1. **站点选在"shift 0"的代码里**：v1.2↔v1.3 之间这 4 个 BL 指令本身**没动**，只是它调用的函数移了，所以编码字变了（`fwid.h:8-10` 注释）。`[O]`
2. **站点不被任何人 patch**：NOVA 自己不 patch，SD loader 也不 patch（`fwid.h:10`）。`[O]`
3. **半字读**而非字读：`*(u16*)` 两次，因为站点可能 2 对齐、且对齐异常可能开着（`fwid.h:28`）。`[O]`
4. **四个字全中才算**（`m12 &= ...`），任何一个是别的值 → `0` → inert。**这是"宁可不动"的核心保证。** `[O]`
5. **本文件是"版本无关"的**：`extract_addrs.py:220`、`mksites.py:32`、`mkv13.py` 都跳过它 —— 因为它**故意同时存两套**值。`[O]`

### 5.2 判定后的行为

`fw.c:590,595,608` `[O]`：

```c
int fw = fwid_detect();
int uh = fw == NOVA_FW ? uh_run(fw) : 0;                 // 只有匹配才回滚
ck.task = nova_task;
if (fw != NOVA_FW) { nova_boot.stage = NB_WRONGFW;       // = 10
                     nova_boot.why = 0x46570000u | fw;   // 'FW' << 16 | 检出的版本
                     ck.task = nova_inert_task; }
```

`nova_inert_task`（`fw.c:557-569`）只做两件事：`dly_tsk(50)` 循环 + 服务 PC 邮箱的 raw call。**不 hook、不 patch、不读文件、不画、不点灯**（`fw.c:554-556` 注释）`[O]`。

启动阶段枚举：`NB_NONE, NB_ENTRY=1, NB_WAIT=2, NB_INIT=3, NB_RUNNING=4, NB_READY=5, NB_SKIPPED=8, NB_SAFE=9, NB_WRONGFW=10`（`boot.h:4-5`）`[O]`。

### 5.3 分发器用同一份指纹 + 每版本文件 API

`fwid.h:33-35` `[O]`：

```c
static const unsigned int FWID_FS_V12[3] = { 0x0031777c, 0x00317888, 0x0031787a };   // fs_open/read/close
static const unsigned int FWID_FS_V13[3] = { 0x00317850, 0x0031795c, 0x0031794e };   // = v1.2 + 0xd4
```

`fwdisp_entry` 用它把**该版本自己的** `fs_open/read/close` 填进 stub 参数（`fwdisp.c:77-83`），stub 拷到 `0x90ff00` 后执行（`fwdisp.c:78-86`）。

### 5.4 GX9 需要换成什么

| 需要 | 具体 | 难点 |
|---|---|---|
| 4 个（建议 6–8 个）**GX9 版本稳定字** | 必须是"A 类 BL，站点本身不移动、不被 patch，callee 在版本间移动过" | GX9 **只有 V1.5 一个版本在手**（`CURRENT.md:14`）→ **无法自证"稳定"**。`未知`/阻断 |
| `FWID_V15[]` 常量 | 从 GX9 v1.5 明文 program 读 4 个半字 | 需要先解密（T03） |
| `FWID_N` / `FWID_ADDR[]` 表 | 与 GX80 完全不同的地址 | 靠 `fwmap` 找 |
| `NOVA_FW` 语义扩成 `(model, version)` | 现在只有 `12`/`13`（`fwid.h:17`、`build.sh:19`） | 要改成 `MODEL=gx9 FW=15` 二维，所有 `fw == NOVA_FW` / `fw == 12 ? ... : ...` 分支要跟着改（`fw.c:595,608`、`fwdisp.c:70,77,84`、`unhook.h:104-105`、`build.sh:20,24,33`） |
| `FWID_FS_V15[3]` | GX9 的 fs_open/read/close | 未知 |
| inert 判定保持"四字全中" | 任何一版 GX9（V1.0…V1.4）都会不匹配 → inert | 这是**正确**行为，但也意味着"用户固件不是 V1.5 就完全不工作" |

> **强烈建议**：`FWID_N` 提到 8，并把 `fwid_detect()` 的返回值改成 `(model_id << 8) | version`，否则 `fw == NOVA_FW` 的整数比较在 GX9 上语义会错（GX9 的"15"和 GX80 的"13"不冲突，但 `fw==12` 的默认值会误命中）。`[I]`

---

## 6. port13 工具链的分步语义

### 6.1 `extract_addrs.py` —— 清点

**扫描面**：见 §2.2。`[O]`

**去注释/去字符串**（`extract_addrs.py:37-63`）：C 的 `/* */`、`//`；asm 的 `@`；Python 的 `#` 与 `"""`；字符串字面量整体抹掉（**但 C 内联 asm 的字符串例外**：`:98-103` 把"看起来像 asm 行"的字符串还原成代码，`asm_strings()` `:65-71` 用 `bl|b|ldr|str|push|...` 前缀判断）。`[O]`

**literal 正则**：`(?<![\w.])0[xX]([0-9a-fA-F]{5,8})([uUlL]*)\b`（`:73`）—— **5–8 位十六进制**，所以 `0x20` 这种短常量不会被当成地址。`[O]`

**分类规则**（`classify()`，`:118-141`），按顺序短路：

| 顺序 | 条件 | 判为 |
|---|---|---|
| 1 | region ∈ {`nova_own`, `mmio`} | `noaddr` |
| 2 | Python 切片边界（前是 `[`/`:`，后是 `:`/`]`） | `noaddr` |
| 3 | 值在 **`NONADDR`** 白名单，或 `(file,value)` 在 **`NONADDR_AT`** | `noaddr` |
| 4 | `can.c` 且正好 6 位十六进制 | `noaddr`（颜色表） |
| 5 | `theme2_layout.inc`：本行第一个十六进制数 == 本值 | `addr:patch`，否则 `enc` |
| 6 | `ram_uncached` 且上下文无 `p_peek/p_poke` | `noaddr` |
| 7 | 上下文匹配 `COLOR` 且不在 shifting 区且无 `p_peek/p_poke/p_call/SITE/FW_/FN_` | `noaddr` |
| 8 | `natmenu_table.inc` | `addr:fninfo`（program/postboot）或 `addr:table` |
| 9 | `settings_ram` | `addr:settings` |
| 10 | `ram` | `addr:ram` |
| 11 | 上下文匹配 `PATCH` 正则 | `addr:patch` |
| 12 | 上下文匹配 `CALL` 正则 **或值为奇数**（Thumb 位） | `addr:call` |
| 13 | 上下文含 `p_peek/p_poke/cp_words/get16/TAB/LUT/REF` 或 region==`program_data` | `addr:table` |
| 14 | 其余 | `addr:ref` |

**`NONADDR` 白名单**（`:21-28`）—— 25 个手工复核过的常量 `[O]`：

```
0x1000000 0xfffffe 0x20000 0x40000 0x80000 0x100000 0x200000 0x400000 0x800000
0x1000193 0x811c9dc5                  ← FNV 哈希种子/乘数
0xffffff 0xff00ff 0xffc400 0xff0000
0x10000000 0x20000000 0x08000000 0x0fffffff 0x4200000
0x13880 0x186a0 0x1fbd0 0x27100 0x30d40   ← ISO ×100（gx80_state.h）
0x550000 0xab0000                     ← pstyle 16.16 定点增益
0x3153434e 0x30385847 0x47444d4e      ← magic
0xa000a 0x404040                      ← emu.py 夜间增量 / MMIO 值
```

**`NONADDR_AT`**（per-file，`:30-33`）：`test/disp/emu_disp.py` 的 0x214000/0x143000/0x384000/0x7dd000、`test/grain/test_g9g.py` 的 0x1f0000/0x1ff000/0x1f0001、`test/video/emu_video.py` 的 0x16e360（码率 1 500 000）、`host/sim.c` 的 0x1fffff。`[O]`

**区间常量**（`:34-35`）`[O]`：
```python
SHIFT_RANGES = [(0x1071b0, 0x7dd2dc), (0x1d78544, 0x1dad000)]     # 平移区（program code + .data）
FW_RANGES    = [(0x20000, 0x7dd2dc), (0x920000, 0x1520000), (0x1c00000, 0x8000000)]
```

**`UNDECIDED` 规则**（`:237-238`）`[O]`：**落在 SHIFT_RANGES 内、且被判成 `noaddr`、且理由不在 {NONADDR 白名单, nova_own, mmio, can.c 颜色表} 的**，一律升级为 `UNDECIDED` —— 这是"你漏了一个真地址"的报警器。`mkv13.py:40-41` 见到 `UNDECIDED` **直接 exit 2**。

**`enc` 检测**（`find_encodings()`，`:143-198`）`[O]`：两种
1. `{0x..,0x..,...}` 字节数组，内容 == `R.bytes12(同文件某 patch 地址, len)`；同行的数组长度门槛 2，不同行 4
2. 同一行/同一 `#define` 名下的 4/2 字节字，值 == `R.bytes12(site, 4|2)`

**工具自身 SKIP**：`src/fwid.h`、`src/fwdisp.c`、`fwdisp.ld`、`test/fw/*`（`:219-221`）`[O]`。

### 6.2 `fwreloc.py` —— 重定位

**模型前提（这是 GX9 移植的决定性约束）**：它需要 `decrypted_v12/` **和** `decrypted_v13/` 两份镜像（`fwreloc.py:26-27,97-99`）`[O]`。整个 shift map 是从"12 字节唯一锚点在两镜像里出现的位置"推出来的（`:102-115`），**没有第二份同型镜像就没有平移模型**。

**模型构建**（`:117-222`）`[O]`：

1. **锚点**：每 2 字节滑窗取 12 字节 FNV-1a 哈希，只留"在两个镜像里都唯一"的锚点；丢弃与左右邻居 delta 都不一致的孤立锚点；`|delta| ≤ 0x400`（`:102-124`）。真实平移在 `-0x8..+0x110`。
2. **分段常数平移表 `dl[]`**：对每个 offset 取"右侧最近的锚点 delta"，且要求左右锚点 delta 相等才算 mapped（`:126-129`）。
3. **把所有差异字节解释掉**（`:134-178`），计数器 `counts`：
   - `ptr`：绝对指针字，`mp(v12) == v13`
   - `ramlit`：RAM literal 对（`:135-136` 的 `ramok`：`0x1c00000..0x8000000` 且 `|Δ| ≤ 0x1000`，或 `0x40000..0x56000` 且 `|Δ| ≤ 0x100`）
   - `tbl`：Thumb BL / B.W / BLX
   - `abl`：ARM BL/BLX
   - `amov` / `tmov`：ARM / Thumb `movw`+`movt` 对
   - 剩下的 `self.real` = **真正的代码改动**（"genuine change"）
4. **函数指纹**（`:196-222`）：找出所有 `push`/`e92d` 开头的 BL 目标作为函数起点；对每个函数体算 **normalised SHA-1** —— 把 Thumb BL/B.W/BLX、ARM BL、`movw/movt`、绝对指针字全部清零（`nh()` `:207-216`），再要求"在各自镜像里唯一"，才建立 `fmap`（v1.2 函数起点 → v1.3 函数起点）。
5. **RAM 证据**（`:179-194`）：构造 `ev[地址] = Counter(delta)`，来源三种：literal 配对、mapped code 里同值的 RAM 字、postboot 里 unmoved 的同值/同 delta 字。

**三分类判定**（`reloc()`，`:284-354`）`[O]`：

| 情况 | 类 | 判据 |
|---|---|---|
| region ∈ {None, `nova_own`, `mmio`} | **high** | 版本无关，`new = a`（`:290-291`） |
| program_code/data **落在平移表的 gap 里**（`not mapped[off]` 或 `off ≥ END`） | **REFUSE** | `new = None`（`:294-295`） |
| program_code：函数指纹**没匹配上**（不在 fmap，即不唯一） | **REFUSE** | 除非窗口校验过（`:306-310`） |
| program_code：函数匹配了，但**函数级 delta ≠ 分段 delta** | **REFUSE** | `:310` |
| program_code/data：`±16 B` 窗口内有 `real` 差异字节或 gap | **REFUSE** | `:313-314` |
| program_code/data：窗口干净 + 函数匹配 | **high** | `:315-316` |
| postboot1/2/5：±16 B 内每个差异字节都能解释成"进 program 的 BL"或"program literal" | **high** | `new = a`（不移动）`:317-333` |
| postboot：有无法解释的差异字节 | **REFUSE** | `:334` |
| RAM：`ev[a]` 只有**一个** delta | **high** | "literal pair(s) name this exact address"`:241-242` |
| RAM：`ev[a]` 有**多个冲突** delta | **REFUSE** | `:243` |
| RAM：被**两侧**夹住且 `dlo == dhi`，`gap ≤ 0x400` 或（delta 0 且在零区） | **high**，否则 **medium** | `:249-252` |
| RAM：无一致证据 | **REFUSE** | `:253` |
| `ram`：literal 证据与 `.data` 布局模型**一致**且原为 medium | **升 high** | `:341-343` |
| `ram`：两者**不一致** | **REFUSE** | `:344-345` |
| `ram`：仅布局模型（`.data` 窗口内） | **medium** | `:346-347` |
| `ram` 且 `a ≥ 0x05000000`（帧缓冲/arena，运行期分配） | **medium**，delta 0 | `:348-349` |
| `settings_ram` 无证据 | **REFUSE** | `:350-351` |

补两个机制：
- **`manual_v13.tsv` 覆盖**（`:273-287`）：手工反汇编复核过的地址被强制视作 **high**，evidence 写 `MANUAL (...)`。现在只有 3 条（`port13/README.md:36`）`[O]`
- **`.data` 布局模型**（`_data_model`，`:255-268`）：`0x1d20000..0x1d8cbdb` 是 .data 初始化镜像 → `RAM = program_addr + 0x15af914`(v1.2) / `+0x15af814`(v1.3)，即 **RAM delta = program shift − 0x100**；`0x1d8cbdb..0x1dad000` 是 .bss → `+0x10`；其余 delta 0。`[O]`

### 6.3 `mkv13.py` —— 重写

流程（`mkv13.py:27-98`）`[O]`：

1. `rows, texts, files = X.collect(src)`；`enc = X.find_encodings(...)`；`encpos` = enc 的位置集合
2. 逐 row：
   - 若该位置已被 `enc` 认领且 `kind != addr:patch` → 跳过（避免双重改）
   - `noaddr` → 跳过
   - `UNDECIDED`（或 `noaddr` 但落在 shifting 区）→ **记 error**
   - `addr:*` → `R.reloc()`；**`conf != high` 或 `new is None` → 记 error**；否则若地址变了，用 `fmt()` 重写
3. `fmt(old,new)`（`:20-25`）**保留前缀大小写、数字位数、后缀**（`u`/`U`/`l`）—— `f'{new:0{w}x}'`，原串大写则输出大写
4. `enc` 逐条：按 `R.bytes13(site_new, len)` 重取，按原串的十六进制/十进制风格 + 分隔符（`, ` vs `,`）+ 首尾空白重写
5. **有 error 且没 `--force` → exit 2，一个文件都不写**（`:69-71`）
6. 拷贝整棵树（忽略 `out`、`tmp.*`、`__pycache__`），写 `sdk13/gx80.h`，按倒序偏移应用 edits（`:73-82`）
7. `LAYOUT` 四个布局常量替换（`:83-92`），前两个模式出现次数必须 == 1，否则 exit 2
8. 写 `V13_REWRITE.tsv`（`file line old new kind confidence evidence` + `UNRESOLVED` 行），打印统计（`:93-98`）

**exit 2 的三种条件**（`[O]`）：
- 任何 `UNDECIDED` literal（`mkv13.py:40-41`）
- 任何 `conf != high` / `new is None` 的地址，且不在 `manual_v13.tsv`（`:44-45`）
- `LAYOUT` 模式出现次数不对（`:91`）

`build.sh:24` 把非零返回翻译成 `"FW=13: mkv13 refused (unverified address / literal): NO v1.3 BUILD"` 并 `exit 2`。

### 6.4 `mksites.py` —— 生成 `unhook_tab.inc`（68 站点）

`[O]` 采集规则（`mksites.py:25-56`）：
- `HELPERS = p_code_patch|jcode|og_put|enc_b|enc_branch|enc_bw|bl_enc|patch_bl|unpatch_bl|bw|bl_ok|site_is|save|same4|is4`
- 抓 `HELPER( <addr或NAME或NAME[i]> )`；`NAME[i]` 时把该文件里 `NAME[] = {...}` 的所有十六进制值都算上
- 额外：`expo.c` 与所有 `*_layout.inc` 的 `{ 0x..., ... }` 表行
- `persistent(a) = 0x20000..0x7d0000 or 0x920000..0x1d00000`（`:29`）

**我的实测**：按此规则得 **92** 个不同站点，其中 **89** 落在 persistent 范围（program_code 48 / postboot1 20 / program_data 18 / postboot2 3）`[D]`。

**三重过滤后降到 68** `[O]`：
1. `:60` —— postboot 区里**纯表行**（`why` 全是 `*:row`）删掉（冷启动时 postboot 可能还没装入，交给 journal）
2. `:64-65` —— `JOURNAL_ONLY = ('feat.c:QL_REF_CODE', 'feat.c:QV_LIT0', 'feat.c:QV_LIT1', 'feat.c:QV_CMP')` 删掉（b18+ 由 journal 负责，且这些代码启动时自己会修）
3. `:70` —— g9_ae 的 6 字节表项补 `+4` 第二窗口

**生成时的硬校验**（`:88-104`）`[O]`：
- 每个站点从 v1.2 镜像取 4 字节；**若该站点在 `decrypted_v12loader` 与 `decrypted_v12` 里字节不同 → 报 "SD-loader patch site" 并 REFUSE**（`:92`）
- `R.reloc(a)` 必须 `high` 且 `new` 非空，否则 REFUSE（`:94`）
- 站点地址必须偶数且 < 32 MiB（`:101`）
- v1.3 delta 必须 4 的倍数且 `-512 ≤ d < 512`（`:103`）

**68 站点实测分布**（我解码 `UNHOOK_A3`）：`program_code` 39 / `program_data` 21 / `postboot1` 7 / `postboot2` 1 `[D]`。

### 6.5 `static_checks.py` —— 仿真无关的交叉校验

9 组检查（`static_checks.py:1-15` 头部 + `:129-258` 实现）`[O]`：

| 组 | 验什么 | 判定 |
|---|---|---|
| **(a) patch 站点/hook** | 站点所在函数在 v1.2 / v1.3 里**逐指令**对比（分支目标与 pc-relative literal 走 `fwreloc` 映射，其余必须一致）；被顶掉的指令分类（pc-relative / 位置无关）；被 patch 的字节在 v1.2 与 v1.3 是否**各自落在一条 64 B cache line 内**；v1.3 站点到 NOVA(`0x800000..0x910000`) 的 BL/B.W ±16 MiB 可达性 | `(a) N sites; M with differences or not relocated`，**期望 M=0** |
| **(b) 被调函数** | **整个函数**对比：prologue（前 16 B）、参数寄存器、被调集合；函数指纹是否 hash 唯一 | 期望只有 `0x3180f0` 一个被标（literal-pool 偏移，手工复核过）`port13/README.md:59` |
| **(c) RAM 全局** | v1.2/v1.3 代码里命名它的 literal 数量（`n12/n13`）；relocation 证据；**`n13 < 2` 的列入 weak**（只能靠 base+offset 到达）；`.data` 平移窗口内每个全局单独列表 | 分 5 类证据计数（`:186-194`） |
| **(d) program_data 表** | 表地址 `-64..+256 B` 窗口逐字对比，差异必须能解释成"指针被重定位" | 期望 0 flagged |
| **(e) 被替换指令的形态** | 把立即数归一成 `#imm` 后比较 `mnemonic op_str`；v1.3 同一位置必须是**同一形态** | 期望全部 `same form` |
| **(h) 内存图** | v1.3 代码里是否有字面量值落在 NOVA 的区间（`0x7dd3d8..0x910000` 与 `0x910000..0x920000`），以及该区间在镜像文件里是否全 0/0xFF | 期望无引用 |
| **(i) v1.3 真正的改动** | 把 `R.real`（真改动字节）+ 平移 gap 聚成 ≤64 B 的连续区间；对每段找 `±0x100` 内的 NOVA 依赖 | 每段人工过一遍 |
| (f)(g) | 代码里引用了但表里没写（未见实现） | — |

输出：`OUT_DIR/static_checks.md` + 每组一个 `.tsv`（`static_checks.py:115-123,259`）。

### 6.6 `matrix.py` —— 双版本回归矩阵

`[O]` `matrix.py:11-25`：13 个 job × 2 版本（`v12` = 当前树，`v13` = `G13/mod` 镜像根）：

```
emu, emu_payload, boot, boot_bin, natcommit, s9handover, video, hud,
disp_160, disp_s1, disp_s2, disp_s3, disp_long
```

调度：`MAXMINE`（默认 2）自己的进程、`MAXALL`（默认 4）全机模拟器进程、`nice -n 19`（`matrix.py:9,39,54`）；`pgrep -f 'python.* (emu\.py|test/\S+\.py)'` 数机器的负载（`:28`）。输出 `OUT/summary.tsv`（`suite ver pass fail exit seconds last line`），可增量续跑（`:32-34,51`）。

配套：`mk13env.py`（造 v1.3 镜像根，把 v1.3 镜像伪装成 `decrypted_v12/`、调整 dump、重定位 `tmp/eveMENU/menu_model.json`）、`mkemu13.py`（从 v1.2 dump 合成 v1.3 RAM，`.data` 里"运行期从不写"的词取 v1.3 初值）`port13/README.md:40-41` `[O]`。

### 6.7 这一步对 GX9 意味着什么（关键判断）

`[D]` 由 §6.2 + §6.3 的代码结构直接推出：

| port13 组件 | GX9 能复用吗 | 原因 |
|---|---|---|
| `extract_addrs.py` 的扫描 + classify + NONADDR | **能，几乎原样** | 与固件内容无关，只认源码形态 |
| `extract_addrs.find_encodings()` | **能** | 只依赖 `R.bytes12()` |
| `fwreloc._anchors` / `_build` 的**平移模型** | **不能** | 需要两份同代镜像求锚点（`fwreloc.py:102-124`） |
| `fwreloc` 的**函数指纹** `funcs()`/`nh()`/`fmap` | **能，但要改造** | 把"v1.2↔v1.3 的 fmap"换成"GX80↔GX9 的 fmap"：不是求 delta，而是求"同一函数在 GX9 的绝对地址"。要求函数体足够 unique（`c12[h]==1 and c13[h]==1`，`:221`）|
| `fwreloc.reloc()` 的**三分类契约** | **必须保留** | 这是"拒绝而非猜测"的核心 |
| `mkv13.py` 的**重写引擎**（`fmt`/enc 重取/TSV/exit 2） | **能，改造输入** | 把 `R.reloc()` 换成 `R.map_to_gx9()` |
| `mksites.py` | **能，改造** | 硬编码了 `decrypted_v12loader`/`decrypted_v12`/`decrypted_v13` 路径（`:71-79`）与 `img()` 的基址（`:80-85`）|
| `static_checks.py` | **能，改造** | 它的 `(a)(b)(d)(e)(h)(i)` 全部靠 `R.reloc` + `img(v,a)`；只要新的 map 提供同样的 `new/bytes12/bytes13` 接口就基本不动 |
| `matrix.py` | **能** | 只是 job 列表 + 进程调度 |

> **结论**：GX9 的地址映射工具**应该新写一个 `fwmap.py`，但它的骨架就是 `fwreloc.py:196-222` 的指纹机器 + `:284-354` 的判定框架**。不要从零发明。`[D]`

---

## 7. 测试与仿真

### 7.1 `emu.py` 需要的镜像与 dump

`[O]` `emu.py:22-45`、`DEVELOPERS.md:277-292`：

| 文件 | 用途 | 缺失后果 |
|---|---|---|
| `<G>/decrypted_v12loader/program.plaintext.bin` | **带 SD loader 的 program 镜像**（NOVA 实际运行的固件） | `emu.py` 启动即 `FileNotFoundError` |
| `<G>/decrypted_v12/postboot1.plaintext.bin` | 取前 `0x3d0324` 字节载到 `0x920000` | 同上 |
| `<G>/decrypted_v12/postboot2.plaintext.bin` | S9 块用（`emu.py:611`） | S9 场景不可用 |
| `<G>/decrypted_v12/postboot5.plaintext.bin` | mksites 用 | 生成站点表失败 |
| `<G>/decrypted_v12/osdover.plaintext.bin` | `_OVR[0]` 在 `0x41000000`（`emu.py:392,372`） | S9 场景不可用 |
| `<G>/decrypted_v13/*` | `FW=13` / matrix v13 用 | v13 不可用 |
| `<G>/dumps/live_data_1d00000.bin` | 载到 `0x1d00000` | 启动失败 |
| `<G>/dumps/live_heap_2100000.bin` | 载到 `0x2100000` | 同上 |
| `<G>/dumps/live_3a00000.bin` | 载到 `0x3a00000` | 同上 |
| `<G>/dumps/gx80_mem_22m.bin` | 取 `0x40000..0x55000`（设置+EEPROM 镜像）与 `0xd20000..0x1600000`（postboot2/5 实际装载） | 设置相关场景全挂 |
| `<G>/dumps/shots/…` | `test/video` MP4 头 | 视频套件 |
| `<G>/tmp/eveMENU/{natmenu_index,menu_model,strings_en_it,avail}.json` | 原生菜单模型 | S9/natm 套件 |
| `<G>/tmp/dayVLOG/out/{VLOGL_LIFT,VLOGL_VGO}.GX3` + `records.json` | V-Log 表（`mkluts` 用） | LUT 生成 |
| `<G>/tmp/build3/grain/tmp/g9kern.py` 等 | `test/grain` 的 G9 参考核 | 颗粒套件 |
| `out/test/NOVA.BIN` + `nova.sym`（或 `--payload` 时 `GX80LDR_nova.BIN` + `nova_payload.sym`） | 被测二进制；符号从中读 `nova_entry`/`_end`/`__far_*`/`nova_state` | `emu.py:26-31` |

工作区定位：`GX80_ROOT` 环境变量，否则从 `developer/` 逐级向上找 `decrypted_v12`（`emu.py:14-15`）`[O]`。

### 7.2 `emu.py` 的内存模型

`[O]` `emu.py:34-45,57-60`：

| 地址 | 大小 | 映射方式 | 内容 |
|---|---|---|---|
| `0x00000000` | `0x8000000` (128 MiB) | `mem_map_ptr` → 一块**共享** `ctypes` 缓冲 `LOW` | DRAM：program 载 `0x20000`、postboot1 载 `0x920000`、live dumps、`0x7dd2dc..0x920000` 填 `0xFF`（"free RAM: garbage"）、NOVA 载 `LOADADDR` |
| `0x10000000` | `0x8000000` | **同一个** `LOW` 指针 | uncached 别名（+0x10000000） |
| `0x0c000000` | `0x800000` | `mem_map_ptr` → `ARENA` | R1 arena（webcam ring 144 KiB） |
| `0x1c000000` | `0x800000` | **同一个** `ARENA` | arena 的别名 |
| `0x30000000` | `0x400000` | `mem_map` | 测试用栈（`call(..., stack=0x30100000)`） |
| `0x08000000` | `0x04000000` | 按需 `mem_map`（`emu.py:499`） | 高清/照片数据 |
| `0x7c056000` | `0x1000` | 按需 `mem_map`（`emu.py:605`） | 显示输出块 MMIO（夜间模式） |
| `0xfff00000` | `0x1000` | `mem_map` | 返回陷阱 `RET`（`emu.py:45`） |
| ≥`0x100000` 的未映射 | — | `_s9_unm` 钩子按需映射整页并记录（`emu.py:374-382`） | 外设寄存器（设置 handler 读） |

初始相机状态（`emu.py:57-60`）：`S=0x01f600c8`、`S2=0x01f5d0c8`、`APP=0x01d6dbd4`、`0x40426=0`、`0x40428=0x102`、`APP=1`、`0x01d6dba0=0x1001`、`0x03c5b1f4=0x18`（录制模式实时取景）、`0x01fc88bc=0`（无按键）、`S2+0x3d1=0`、`S2+0x8f7=0`。`[O]`

**关键点**：emu 只有 `0x20000..0x7dd2dc` 的 program code 与 `0x920000..` 的 postboot1 是**真镜像**；`0x7dd2dc..0x920000` 是 `0xFF` 垃圾（NOVA 自己清 BSS）；`0x1c00000..` 的 RAM 是**快照 dump**，不是模型。`[O]`

### 7.3 emu 的场景（`emu.py` 的 block 结构）

`[O]` 从 `main` 的开关与 block 名：`--build2`（只跑启动+菜单序列+build-2 block，~15 min）、`--s9`、`--grain`、`--g9p`（各跑启动 + 单个 build-3 block）、`--payload`（整场景跑在 payload 上）；完整跑 ~70 min（`ENGINEERING-NOTES.md:374`）。块包括：启动/等待/安全启动、菜单按键序列、S9 菜单端到端、G9P 端口特性（Auto-ISO、EC、Fn、风格）、G9G 颗粒、显示所有权（换页帧校验）、LUT/图像引擎、开门 4K24p、暖重启。`[O]`

### 7.4 `test/fw/emu_fwcheck.py` 验什么

独立小 harness，**不需要 RAM dump**（`emu_fwcheck.py:2`）`[O]`：

**A. 8 个组合的固件身份**（`built ∈ {12,13} × fw ∈ {12,13} × {NOVA.BIN, payload} × {release, test}`，共 16 个 tag，`:106-120`）：
- **匹配**：`nova_entry` 建任务，任务等到相机（stage `NB_WAIT=2`），`nova_boot.flags` 的 bit8-15 == 固件号
- **不匹配**：stage `NB_WRONGFW=10`，`why == 0x46570000|fw`，inert 任务在跑
- **两种情况下**都断言：**没有执行任何一条固件指令**，除了 `acre_tsk 0x2cc70` / `sys_ticks 0x325e8` / `dly_tsk 0x2e53c`（`KERNEL` 表 `:26`）；**没有写固件 code 区**（`self.code_writes`，低 RAM `0x3c000..0x40000` 除外 `:83`）
- **未知固件**：抹掉一个 id 字（`mu.mem_write(0xa0080, 4 个 0)`，`:45`）→ 也是 inert

**B. 卡片分发器**（`fwdisp.c`）：v1.2 上载 `a:\NOVA12.BIN`、v1.3 上载 `a:\NOVA13.BIN`，用**该固件自己的** `fs_open/read/close`（`FS` 表 `:27`），校验 GXLD magic，调 payload 入口。错误码：缺文件 `-201`、未知固件 `-199`、不是 payload `-203`；卡在 NOVA 运行时重插 → 重载 → 入口返回 1（任务活着）→ 镜像完好 `[O]`。

### 7.5 各测试套件的依赖

`[O]` `DEVELOPERS.md:296-318` + 各文件头：

| 套件 | 需要 | 说明 |
|---|---|---|
| `test/lut/compose_check.py` | `cc`、numpy、`out/NOVALUTS.BIN` | `lutc.c` 9³ 整数 LUT 数学 vs 浮点参考 |
| `test/lut/vlog_check.py` | `cc`、numpy | `cube.c` 的 V-Log 底 |
| `test/hud/build.sh` + `emu_hud.py` | 工作区、`stub.c`、unicorn | HUD 合成器单独跑；**真固件 present 路径 `0x966d08→0x9724be→0x972e5a→0x964408`**，只仿真 GPU/EGL 与 AVIO 平面设置器 |
| `test/disp/build.sh` + `emu_disp.py` | 工作区、`stub_new.c`/`stub_old.c`、unicorn | 对抗性显示所有权：真换页/可见性路径 + 随机交错的固件步骤；`old` 需要修复前源码 |
| `test/boot/emu_boot.py [--bin]` | 工作区、unicorn | payload 启动、崩溃循环断路器、安全启动、`NOVA.CFG` 自动保存、指示灯、语言；`--bin` 用 NOVA.BIN |
| `test/boot/emu_cfgrt.py` | 同上 | 每个持久设置跨重启存活 + 特性真生效（29:59、touch、Cinelike、L.Mono D、EC-in-M、grain）|
| `test/boot/emu_fsgate.py` | 同上 | 录制前后不碰文件系统（真机死机回归）|
| `test/boot/emu_warm.py` | 同上 | 暖重启 W1-W4（同版本/不同版本/直载 payload/开门状态）|
| `test/natm/test_natcommit.py` / `test_s9handover.py` | 工作区、`tmp/eveMENU`、unicorn | 原生设置提交 / S9 交接；跑真固件的菜单打开 `0x2308ec`、二级提交、一级行 handler、退出路径 `0x3cf4e4` |
| `test/video/emu_video.py` | 工作区、`dumps/shots/*`（MP4 头）、unicorn | 开门、4K24p、码率；**故意把 UI 任务压住**以复现"选项自己取消" |
| `test/grain/test_g9g.py` | 工作区、`tmp/build3`、capstone、unicorn | 颗粒核 vs G9 参考实现（位精确）|
| `test/film/verify.py` | Film-Luts clone、测试照片、rawpy | ΔE2000 |
| `test/fw/emu_fwcheck.py` | 工作区（含 v1.3）、`CARD=1` 构建产物 | 见 §7.4 |

**`test/fw/` 被 `extract_addrs` 跳过**（`extract_addrs.py:221`），所以它里面的固件地址（如 `KERNEL` 表、`FS` 表）不会被重定位 —— 这是有意的：它要"用另一个版本的地址去测错的版本"，必须留原值。`[O]`

---

## 8. 型号假设清单（GX80 专属）

按"必须改 / 可保留 / 待定"分三类。每条给证据与理由。

### 8.1 必须改（不改就不工作）

| # | 假设 | 证据 | 为什么必须改 |
|---|---|---|---|
| M1 | **全部 917 个固件地址** | `addrmap_v12_v13.tsv` | GX9 是不同 SoC 固件，地址全不同 |
| M2 | **917 个地址里的 122 个"原字节"** | `addrmap` 第 10 列非空 | 每个 patch 都先比对原字节，不同则拒绝（§3.7） |
| M3 | **`sdk/gx80.h` 的 15 个入口地址** | `gx80.h:6-27` | 全部是 v1.2 program 里的绝对地址 |
| M4 | **`FWID_ADDR/V12` 四字指纹** | `fwid.h:19-22` | 换 GX9 必须重选站点与期望值（§5.4） |
| M5 | **`FWID_FS_V1x` 文件 API 三元组** | `fwid.h:33-35`、`fwdisp.c:77` | 分发器要用"该固件自己的" fs API |
| M6 | **SD loader 的装载点 `0x3f000` 与它自己的 hook `0x1A7EE0`** | `installer/project/loader/loader_v6_final.json`（`blob_addr:258048`、`hooks[0].addr:1736416` = `0x1A7EE0`，把 `bl 0x1A77E6` 改成 `bl 0x3F000`）`[D]` 我已解码验证 | 这是 NOVA 能被启动的**前置条件**；且它**不在 917 条清单里**（我 grep 过 addrmap，0 命中）——port13 的工具链完全看不到它 |
| M7 | **屏幕几何 `SCR_W=720 / SCR_H=480`** | `plat.h:4-5` | 菜单/HUD/带状缓冲全部按此写死；GX9 屏幕分辨率 `未知` |
| M8 | **OSD 缓冲基址 `0x0564cd00` / `0x059d0d00`、stride `5120`** | `fw.c:21-23` | 直接 CPU 写屏 |
| M9 | **触摸记录 `0x01fc3bcc` 与 640×480 坐标系**（含 `x + (x>>3)` 的非线性映射） | `fw.c:299,308-309` | GX9 触摸面板不同 |
| M10 | **键位 mask**（`K_HALF=0x01 … K_FN1=0x80000`） | `plat.h:45-46` | 键扫描掩码按机型 |
| M11 | **任务 TCB 数组 `0x01d004b4` / stride `0x144` / `id ≤ 219`** | `fw.c:575,610`、`unhook.h:69-71` | 内核数据结构布局 |
| M12 | **`0x964408` swap 漏斗**（NOVA 靠它独占屏幕） | `disp.c:11-14`、`hud.h:7-8` | GX9 是否有等价"每次 buffer 交换必经"的点 `未知`；没有它就**没有屏幕所有权**，整个菜单显示模型要重做 |
| M13 | **`0xa355c` UI 消息循环 `bl 0x2b903e`** | `native.c:36-49` | 所有"在 UI 任务里跑"的功能都走这条；没有它 → 所有 setter 类功能失效 |
| M14 | **`natmenu_table.inc`（58 KB 原生菜单模型，392 条地址）** | `natmenu_table.h`/`DEVELOPERS.md:186` | GX9 菜单结构不同 → 整表作废 |
| M15 | **`s9place.inc` / `s9names.inc` / `natmenu_index.json` 的 S9 菜单映射** | `src/s9place.inc`、`src/s9names.inc`、`emu.py:392` | 依赖原生菜单树 |
| M16 | **照片风格 8 行 → 加 Cinelike D/V（8,9）与 L.Mono D（0x29..0x2c）** | `native.c:138,144-156`、`emu.py:822` | 依赖 style 描述符表 `0x61b888..0x61f4c0` 全 40 处 + 菜单值表 `0x1d22594` |
| M17 | **传感器全宽 `4592×3448`、采集窗口 `4128×3096`、LVM 35、sensor drive id `0x40000024`、时序行 21** | `opengate.c:40-43,46-47`、`expo.c:68-81` | GX9 是 20 MP（`未知`具体读出行），4K24p/开门全部要重做 |
| M18 | **"16 MP → grain class"分档 `12000000 / 6000000`** | `g9grain.c:171` | GX9 20 MP 会落到 class 3 |
| M19 | **区域 EG / PAL 帧率假设（25/50 而非 30/60）** | `DEVELOPERS.md:389`（"region EG"）、`docs/region-unlock.md` | 开门/24p/码率/HDMI 格式的可用性判断 |
| M20 | **可变内存池 3 位置 `0x02e2baa0` / `ref_mpl 0x33c68` / `pget_mpl 0x2ea1c` / `rel_mpl 0x2f244`** | `fw.c:149-164` | 胶片标签 4 槽租借 |
| M21 | **journal 地址 `0x90a800..0x90ff00`、stub `0x90ff00`、NOVA 基址 `0x80c000`/`0x800000`、FAR `0x7dd300`**（**GX9 上这五个全部与 program 镜像 `0x80000..0x9f0000` 重叠，必须整体重选**，见 §4.6） | `unhook.h:21-24`、`fwdisp.c:25`、`build.sh:18`、`nova.ld:15` | 全部依赖"固件镜像在 `0x7dd2dc` 结束 + `0x910000` 以下空闲"；GX9 程序镜像大小 `未知` |
| M22 | **USB webcam：`04da:2370`、HDMI/VFmt 12 字配置、`0x1f5631c` HPD 字节、编码器回调 `0x2def05/07/e5`** | `usbcam.h:191-193,231-257`、`docs/region-unlock.md` | 硬件接口层 |
| M23 | **夜间模式 MMIO `0x7c05646c`、LCD/VF 表 `0x1d75f44`** | `g9_night.c:17-21` | 显示块寄存器 |
| M24 | **`gx80_state.h` 的全部状态偏移（S/S2 结构、`0x2bc` Tv、`0x2ba` Av、`0x152` ISO…）** | `gx80_state.h:33-37,40-56` | 设置结构体布局 |
| M25 | **画质列表 `.data 0x1d2100c`（`{u16 id,u8,u8,u32}` 行、`0xffff` 终止）+ 6 个 code 引用 + 5 个 data 引用** | `feat.c:223-226,248-250` | 隐藏画质功能 |
| M26 | **`g9_camset` 的 U 区布局与槽位区域** | `g9_camset.c:14-31`（`U_BASE=0x40000`、`0x42e00+0x100k`、`0x41c04+4k`） | 保存/恢复相机设置 |
| M27 | **`g9_folder` 的 DCF 状态 `0x03e213e0`、U 区文件夹字、`"_PANA"` 位置 `0x52f20`** | `g9_folder.c:4-8` | 文件夹/文件名 |
| M28 | **中文/多语言包**：`NOVALANG.BIN` 是 NOVA 自己的（可保留），但**相机原生菜单的字符串 id**（`osdover`，UI id = osdover index + 0xc0，`pstyle.c:279-281`）必须重取 | `pstyle.c:278-283`、`theme2.c` | 主题/S9 菜单显示的原生文案 |

### 8.2 可保留（与机型无关）

| # | 内容 | 证据 |
|---|---|---|
| K1 | 渲染器、设计系统、菜单引擎、S9 菜单布局代码 | `gfx.c`、`ui.c`、`menu.c`、`pages.c`、`s9menu.c`（只依赖 `SCR_W/H`） |
| K2 | 图像学：LUT 数学、`.cube` 解析、9³ 编码、胶片库 | `lutc.c`、`cube.c`、`looks.c`、`filmdb.c`、`lut3d.c` |
| K3 | 文件格式：`NOVA.CFG`、`NOVALUTS.BIN`、`NOVALANG.BIN`、`NOVALOOK.GXL`、`THEME2UI.BIN`、`THEMEDCW.BIN` | `feat.c`、`i18n.c`、`theme2.c` |
| K4 | 字体/图标资源（`assets.c` 71 万字节，生成物） | `src/assets.c` |
| K5 | 翻译文本（`lang/*.txt` 11 种） | `lang/` |
| K6 | 缓存纪律、journal 格式、unhook 逻辑、`p_code_patch` 实现 | `fw.c:52-91`、`unhook.h` |
| K7 | 显示所有权状态机（若 GX9 有等价 swap 点，`disp.c` 逻辑本身可留） | `disp.c` |
| K8 | 构建链（`build.sh` 结构、三个 `.ld` 形状、mksites 机制） | `build.sh`、`*.ld` |
| K9 | 工具链骨架（`extract_addrs`/`static_checks`/`matrix` 的框架） | §6 |
| K10 | 崩溃循环断路器、安全启动（DISP. 长按）、PC 邮箱协议 | `fw.c:430-490,400-413` |

### 8.3 待定 / 未知

| # | 问题 | 为什么不知道 |
|---|---|---|
| U1 | GX9 屏幕分辨率和 OSD 缓冲布局 | 需要明文镜像 + 反汇编；GX9 是 1240k 点 3" 屏，可能是 720×480，`未知` |
| U2 | GX9 是否有 `0x964408` 等价的"每次换 Buffer 必经"漏斗 | 需要反汇编 display 驱动路径 |
| U3 | GX9 是否复用 µITRON/ThreadX 内核与同一 TCB 布局 | `0x54485244`('THRD') 魔数可搜；`未知` |
| U4 | GX9 的 fs_* API 是否同签名同语义 | 只有拿到明文才能验 |
| U5 | GX9 的 4 个（或 8 个）"版本稳定字"在哪 | 只有 V1.5 一份镜像，无法自证稳定 → **建议先搞 V1.4**（`未知`是否可得） |
| U6 | GX9 的 program 镜像长度与 `0x7dd2dc` 之后是否仍全 `0xFF` | 决定 FAR/`0x910000` 上界是否成立 |
| U7 | GX9 的 `0x40000..0x56000` 是否仍是设置区 | `未知` |
| U8 | GX9 的低 RAM `0x3f000` 是否空闲（loader 要装在那里） | `未知` |
| U9 | GX9 是否也有 `osdover` 段、基址是否 `0x41000000` | `未知` |
| U10 | GX9 的 body/region 变体（EG/EB/…）是否同固件 | Panasonic 通常同固件不同 flag，`[I]` 但未验 |
| U11 | GX9 的 4K 24p 是否需要（GX9 原生有 4K30p/24p？） | 若原生已有，`expo.c`/`opengate.c` 的 200+ 行可直接砍掉 → **工作量大幅下降**。`未知`，但这是**最值得先查的事** |
| U12 | GX9 V1.5 之前是否还有 V1.0..V1.4 可做差分 | 决定 §6.7 的"用两个 GX9 版本自建平移表"策略是否可行 |

---

## 9. 结论：新增 GX9 目标需要新建/修改的文件清单

### 9.0 前置阻断项（先做，否则后面全是空转）

| # | 事项 | 现状 | 出处 |
|---|---|---|---|
| **P1** | 解析 GX9 UPD 容器（TOC、各节偏移/长度/校验） | **已落地（并行任务 T02，本报告写作期间）**：`fw/parse_upd.py` + `reports/gx9_toc.json`（36 段；其 docstring 提到的 `reports/upd-format.md` 在我交付时尚未出现）；`_todo.json` 里 T02 仍标 open，本报告不为其正确性背书 | `fw/parse_upd.py`、`reports/gx9_toc.json`、§4.6 |
| **P2** | 把 program / postboot1-5 / osdover 解成明文 | **无**（T03 open） | `_todo.json:4` |
| **P3** | GX9 RAM dump（至少 settings+EEPROM 区 `0x40000..0x55000`、`0x1d00000`、`0x2100000`、`0x3a00000` 三块） | **无** | `emu.py:39-40,390` |
| **P4** | GX9 的 SD loader（等价于 `loader_v6`）：hook 站点 + 装入点 | **无**，且上游 loader 源码不公开（`DEVELOPERS.md:435`） | — |

> P1-P3 是数据问题；**P4 是真正的项目级阻断**：没有 loader，GX9 上连"跑一段自己的代码"都做不到。`[D]`

### 9.1 施工顺序（依赖严格递增；每项给验收）

> 目标路径。**`repo/` 保持只读**，所以 GX9 的工作全部落在 `nova-gx9/` 的平行目录里；需要改动上游文件时，采用"镜像 + 补丁"方式（复制到 `nova-gx9/work/gx9/` 再改），而不是原地改。

| 序 | 文件（新建 N / 修改 M） | 依赖 | 内容 | **验收方式** |
|---|---|---|---|---|
| 1 | `nova-gx9/fw/parse_upd.py`（**已落地，T02**） | P1 | 读 `UPD\0` 容器，输出 TOC（节名/偏移/长度/`load_addr`）与每段的 SHA-256 明文 oracle，写 `reports/gx9_toc.json` | 已满足：退出 0、36 段、每段 `file_off = payload_off + data_shift` 自洽、`payload_bytes = 102,534,144`。**仍需补的验收**：① `size` 字段是压缩尺寸还是装载尺寸，必须用明文长度交叉验证（§4.6 的"装载区间"全部依赖它）；② 每段 `load_addr` 与 `loader1-3` 的实际装载行为对上（`loader1` 的 `load_addr=0` 可疑） |
| 2 | `nova-gx9/fw/extract_sections.py`（N） | 1 | 按 TOC 切出各节到 `fw/_scratch/sections/` | 每个节文件大小 == TOC 长度；`sha256` 记入 `reports/gx9_sections.json` |
| 3 | `nova-gx9/fw/decrypt_gx9.py`（N） | 2 | 解密/解压 program + postboot1-5 + osdover → `fw/decrypted_gx9/*.plaintext.bin` | `capstone`（Thumb）在 program 前 64 KiB 能解出合理 prologue（`push {…,lr}` / `e92d…`）与合法 BL，**未定义指令率 < 1%**；`0x20000` 处第一条指令是 `push` 系（参照 GX80 `gx80.h:1` 的约定）[I] 若 GX9 不同则记录偏差 |
| 4 | `nova-gx9/reports/gx9_memmap.md`（N） | 3 | 从明文里量出：program code/data 分界、镜像结束地址、postboot1/2/5 基址、osdover 基址、settings 区、`.data` 初始化窗口 | 每个数字给"推导过程 + 交叉验证"（例如：`0x7dd2dc` 之后到下一个段是否全 `0xFF`；`0x20000` 起是否有 ELF-like 头缺位）。人工复核 |
| 5 | `nova-gx9/tools/gx9/fwmap.py`（N） | 3,4 | **骨架照抄 `fwreloc.py:196-222`** 的函数指纹机器：对 GX80 v1.2 明文与 GX9 v1.5 明文各自建 `funcs()` + normalised SHA-1；建 `fmap_gx80→gx9`；输出 `(gx80_addr → gx9_addr, confidence, evidence)`。**没有平移模型**（§6.7） | ① 对 `addrmap` 的 917 条里属于 `program_code`/`program_data` 的 378 条，给出 `high/medium/REFUSE` 三分类，`REFUSE` 显式 `unknown`（不猜）；② `high` 必须有"函数体指纹唯一 + 函数内偏移一致 + ±16 B 邻域（重定位后）字节一致"三条证据；③ 输出 `reports/gx9_addrmap.tsv`，列 = `gx80 kind gx9 conf evidence users`；④ **自检**：把 GCC/LLVM 编的同一段 C（例如 `lutc.c` 的纯函数）在两边各编一次，验证指纹机器能配对（阴性/阳性对照） |
| 6 | `nova-gx9/reports/gx9_addrmap.tsv`（N） | 5 | 917 行映射，REFUSE 保持 unknown | 每行有 `conf` 与 `evidence`；`high` 行数 / `REFUSE` 行数写明；**`REFUSE` 的地址必须在 `gx9_port_blockers.md` 里有一条对应的"人工反汇编任务"** |
| 7 | `nova-gx9/sdk/sdk_gx9/gx9.h`（N） | 6 | 由 `gx80.h` 逐条重写；**每一行尾部加 `/* evidence: ... */`** | 与 `gx80.h` 符号名一一对应（15 个）；`clang --target=armv7a-none-eabi -mthumb -fsyntax-only` 通过；每个地址在 `gx9_addrmap.tsv` 里能查到且 `conf == high`，否则该行必须写 `UNKNOWN` 并有 blocker 条目 |
| 8 | `nova-gx9/work/gx9/src/fwid.h`（M，镜像自 `src/fwid.h`） | 3,7 | 加 `FWID_V15[]` + `FWID_ADDR_GX9[]`；`FWID_N` 提到 8；返回值改 `(model<<8)|version`；`FWID_FS_V15[3]` | ① `MODEL=gx80 FW=12` 与 `MODEL=gx80 FW=13` 行为**逐位不变**（用 `test/fw/emu_fwcheck.py` 的 16 个 tag 全 PASS 证明）；② `MODEL=gx9 FW=15` 在 GX9 镜像上 `fwid_detect()==(1<<8)\|15`；③ 在 GX9 镜像上抹掉任一 id 字 → 返回 0 → inert |
| 9 | `nova-gx9/work/gx9/src/plat.h`（M） | 4,8 | 把 `SCR_W/SCR_H`、`FAR` 区起点、键位 mask、`K_*` 常量抽到 `model_gx9.h`；`plat.h` 变成 `#include` 它 | 两个型号都能编过；`host/sim` 仍能跑（截图分辨率随之变） |
| 10 | `nova-gx9/work/gx9/build.sh`（M） | 8,9 | 加 `MODEL` 变量（`gx80`/`gx9`）；`FW` 语义扩展；`out/gx9/` 输出；`SDK=sdk_gx9`；`mksites9.py` 调用；`FW=15` 时走 `mkv15.py`（若采用 §6.7 的"两版本 GX9 差分"路线） | `MODEL=gx80 ./build.sh` 与 `MODEL=gx80 FW=13 ./build.sh` 产物与改动前**字节相同**（sha256 对比）；`MODEL=gx9 FW=15 ./build.sh` 退出 0 且打印 `_end` |
| 11 | `nova-gx9/work/gx9/nova_gx9.ld` / `nova_payload_gx9.ld`（N） | 4 | `NOVA_BASE`（GX9 空闲尾）、`.far` 起点（GX9 镜像结束地址向后对齐）、`_end` 上界（`0x910000` 或 GX9 等价）、`.data ≤ 0x2000` | 断言全过；`_end` 距上界 ≥ 40 KiB（沿用上游规则 `ENGINEERING-NOTES.md:180`） |
| 12 | `nova-gx9/tools/gx9/mksites9.py`（N） | 5,10 | 照抄 `mksites.py`，把镜像路径换成 `decrypted_gx9/`，把 `img()` 基址换成 GX9 的 | 输出 `unhook_tab_gx9.inc`；站点数、每站点原字节、v1.3→v1.5 的 delta 表打印出来；**对每个站点断言"该站点在 GX9 明文里的字节 ≠ 0x00/0xFF 且能解出一条合法指令或合理数据"** |
| 13 | `nova-gx9/work/gx9/src/unhook_tab.inc`（N，生成物） | 12 | GX9 版 68±N 站点表 | 与 12 的输出逐字节一致 |
| 14 | `nova-gx9/work/gx9/src/fwdisp.c`（M） | 8 | `fwid_detect` 的 model 分支；`FWID_FS_V15`；文件名 `NOVA15.BIN`；`STUB_AT` 若 GX9 不同则改 | `test/fw/emu_fwcheck9.py` 的分发器部分全 PASS（含 `-199/-201/-203` 三个错误码、卡重插返回 1） |
| 15 | `nova-gx9/work/gx9/emu_gx9.py`（N，从 `emu.py` 派生） | 3,4,10 | 换镜像路径、`mem_map` 区间、dump 文件、`0x41000000` osdover 基址；保留全部场景 | 在 GX9 镜像 + GX9 dump 上能跑到"第一个 block 结束不崩"；`prog(a,n)` 边界正确 |
| 16 | `nova-gx9/work/gx9/test/fw/emu_fwcheck9.py`（N） | 14,15 | 加 GX9 组合：`built ∈ {12,13,15} × fw ∈ {12,13,15}` | 全部 **36** 个 tag（`built`×2 风格×2 payload = 3×3×2×2）PASS/FAIL 明确；**匹配的 12 个必须"任务等到相机"（stage 2），不匹配的 24 个必须 `NB_WRONGFW`（stage 10）且"零固件指令执行、零 code 写"** |
| 17 | `nova-gx9/tools/gx9/static_checks9.py`（N） | 5,10 | 照抄 `static_checks.py`，把 `R.reloc` 换成 `R.map_to_gx9`，把 `img(12/13,·)` 换成 `img(gx80/gx9,·)` | 输出 `reports/gx9_static/`：`(a)` patch 站点 0 flagged、`(b)` 被调函数只有已知例外、`(d)` 表 0 flagged、`(e)` 全 `same form`、`(h)` GX9 代码不引用 NOVA 区间 |
| 18 | `nova-gx9/tools/gx9/matrix9.py`（N） | 15,16,17 | 照抄 `matrix.py`，SUITES 换成 GX9 可跑的集合 | `summary.tsv` 里每行 `fail == 0`，或每个 FAIL 在 `gx9_port_blockers.md` 有归因 |
| 19 | `nova-gx9/reports/gx9_port_blockers.md`（N） | 5,6,17,18 | 所有 `REFUSE` 地址、所有 `unknown`、所有 FAIL 的归因与下一步 | `todo_gate` 能对每条开一条 todo；无"无主未知" |
| 20 | `nova-gx9/reports/GX9-PORT-REPORT.md`（N） | 全部 | 交付报告 | `tests/todo_gate.py` 输出 open=0 |

### 9.2 可以**直接砍掉**的范围（如果 U11 成立）

若 GX9 原生已有 4K 24p / 24.000 帧率（`未知`，必须先查），则以下**整段不需要移植**，工作量减少约 1/3：

| 砍掉 | 行数 | 依据 |
|---|---|---|
| `src/expo.c` 的 4K24p + 时间重定时部分 | 562 行整文件（除 Synchro Scan 与 EC-in-M） | `expo.c:1-2,44-128` |
| `src/opengate.c` | 115 行整文件 | `opengate.c:1-18` |
| `src/usbcam.c` 的 HDMI 部分 | 部分 | `usbcam.h:236-242` |
| `expo.c` 的 `PFW`/`PT8`/`PE24` 三个表（共 17 个 patch 地址） | — | `expo.c:49-81` |

`[I]` 这是**最先该查的一件事**：它能把 §9.1 的第 6/12/13 步的地址数量从 917 降到 ~700，并且去掉最难的传感器时序类站点。

---

## 附录 A：本文用到的度量复算脚本（可直接跑）

见 `reports/appendix_census.py`（随本文交付）—— 复现 §2.2.2 的 **2480 / 1255 / 114** 与 §6.4 的 **92 / 89 / 68**，并验证 `0x1A7EE0` 确实**不在** `addrmap` 里（B3 疑点）。

```sh
cd nova-gx9/repo/developer && python ../../reports/appendix_census.py
```

## 附录 B：疑点清单（施工前必须回答）

| # | 疑点 | 影响 |
|---|---|---|
| B1 | `addrmap` 917 条 vs 我算的 1260 唯一值，中间 343 个常量是否**全部**判对？ | 漏判 → `mkv15` 误改常量 → 静默错误 |
| B2 | `osdover` 落在 `mmio` 被无条件 `noaddr`（§2.2.3） | GX9 若换基址 → 所有 osdover 引用静默错位 |
| B3 | loader hook `0x1A7EE0` 不在 917 条里（§8.1 M6） | GX9 需要独立的 loader 移植，tool 链帮不上 |
| B4 | `natmenu_table.inc` 392 条地址（43%）绑死 GX80 菜单树 | 该表要整个重生成，不是"改地址" |
| B5 | `0x964408` swap 漏斗在 GX9 是否等价存在 | 没有它 → 屏幕所有权模型崩 |
| B6 | GX9 只有 V1.5 一份镜像，无法自证"版本稳定字" | `fwid.h` 的整个设计前提缺失 |
| B7 | 6 份独立的 BL/B.W 编码器（§3.2）重复实现 | 移植时容易只改一份，漏其他五份 → 建议先合并成一个 |
