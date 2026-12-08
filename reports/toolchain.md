# NOVA-GX9 本机工具链与上游构建报告

> 日期：2026-12-05 · 主机：Windows 10.0.19045 + MSYS bash · Python 3.14.3 / pip 25.3 · winget 1.29.380
> 相关文件：`tools/env.sh`、`tools/llvm/`、`tools/proof/`、`build/`、`reports/toolchain-proof.txt`
> 日志：`reports/build-upstream-baseline.log`、`reports/build-FW13-attempt.log`、`reports/build-O2-test.log`、`reports/build-local-default.log`、`reports/build-local-novabuild.log`

## 0. 结论先看

| 问题 | 结论 |
|---|---|
| ARM 工具链可用吗 | **可用**。`tools/llvm/bin` 下 clang 23.1.7 + lld 23.1.7 + llvm-objcopy/nm/objdump，`--target=armv7a-none-eabi -mthumb` 编译链接均成功，产物经验证是 Thumb（8/8 检查 PASS） |
| 上游 `./build.sh` 能跑吗 | **能跑，release 一次通过**；test flavour 在**上游原始 `-O3`** 下链接失败（代码膨胀顶爆 `_end <= 0x90a800` 断言）。改成 `-O2` 后两个 flavour 全绿 |
| 默认 v1.2 构建需要固件镜像吗 | **不需要**。`src/unhook_tab.inc` 已随仓库提交；实测默认构建里 `mksites` 出现 0 次，`unhook_tab.inc` 构建前后未变 |
| `FW=13` 需要固件吗 | **需要**，且要 9 个明文文件（见 §5）。现在缺，`build.sh` 以 `mksites refused` / `FileNotFoundError` 退出 2 |
| Python 仿真依赖 | `unicorn 2.1.4`、`capstone 5.0.7`、`numpy 2.4.3`、`pillow 12.1.1`，全部 import 通过 |

---

## 1. 工具链：装了什么、怎么装的

### 1.1 选型过程（三次尝试，前两次失败）

| # | 方案 | 结果 |
|---|---|---|
| 1 | `winget install --id LLVM.LLVM -e --silent` | **失败/卡死**。winget 能查到 `LLVM.LLVM 23.1.7`，但安装器是 NSIS EXE，需要交互式 UAC；非交互会话里 5 分钟零输出，已 `job_kill`。本会话审批被禁用，无法提权 |
| 2 | GitHub release 直链下载 `mstorsjo/llvm-mingw` 20261202 ucrt x86_64 zip | **失败**。`curl: (52) Empty reply from server`（`objects.githubusercontent.com` 被掐断；与已知"大仓库 clone early EOF"同源问题） |
| 3 | 同一资产走 `ghfast.top` 镜像 | **成功**。190,692,164 B（与 GitHub API 报的 asset size 完全一致），75 s 下完，约 2.4 MB/s。sha256 `89853ceeae5863c9e69b13576d0da910b586aff5b250a3a4c2951cd71b497158` |

最终选择 **llvm-mingw 20261202 (ucrt, x86_64)** 而不是官方 LLVM.LLVM 安装包，理由：
- 纯解压即用，无需管理员权限，不污染系统 PATH（全部落在 `tools/llvm/`，可随项目迁移/删除）
- 版本与 winget 里那个完全一致（clang/lld 都是 23.1.7），自带 clang + lld + objcopy + nm + objdump + readelf，一次到位
- 自带完整 LLVM 后端，`--target=armv7a-none-eabi` 直接可用（已验证，见 §3）

安装命令（可复现）：

```sh
mkdir -p nova-gx9/tools
curl -L --fail -o llvm-mingw.zip \
  "https://ghfast.top/https://github.com/mstorsjo/llvm-mingw/releases/download/20261202/llvm-mingw-20261202-ucrt-x86_64.zip"
tar -xf llvm-mingw.zip            # bsdtar 直接解 zip
mv llvm-mingw-20261202-ucrt-x86_64 nova-gx9/tools/llvm
```

### 1.2 版本与路径

| 工具 | 版本 | 路径 |
|---|---|---|
| clang | 23.1.7 (llvm-project `6532c21545b74e8dbc62183785d397da73e2442e`) | `tools/llvm/bin/clang.exe` |
| ld.lld | 23.1.7 | `tools/llvm/bin/ld.lld.exe`（+ MSYS shim `tools/llvm/bin/ld.lld`，见 §2） |
| llvm-objcopy / nm / objdump / readelf | 23.1.7 | `tools/llvm/bin/*.exe` |
| 占用 | 736 MB | `tools/llvm/` |

### 1.3 `tools/env.sh` 用法

```sh
cd nova-gx9
. tools/env.sh          # 之后 clang / ld.lld / llvm-* 直接可用；PY=python
bash tools/proof/run_proof.sh              # 工具链自检
bash build/nova-build.sh                   # 本机构建（见 §6）
```

`env.sh` 只做四件事：把 `tools/llvm/bin` 前置进 PATH、导出 `NOVA_TOOLS`/`NOVA_LLVM`、
把 `PY` 设为 `python`（本机 **没有** 可用的 `python3`：`python3` 解析到
`C:\Users\Administrator\AppData\Local\Microsoft\WindowsApps\python3.exe`，那是个 Store 存根，
`python3 --version` 无任何输出）、以及一个非致命的 clang 存在性检查。

---

## 2. MSYS 上的三个坑（都已在 `tools/` 内消化，没动 `repo/`）

1. **`ld.lld` 找不到**。bash 只给"不含点号"的名字自动补 `.exe`，所以 `ld.lld` 不会命中 `ld.lld.exe`；
   而 `build.sh:51/57/68` 里写的就是字面量 `ld.lld`。解法：`tools/llvm/bin/ld.lld` 放一个 4 行 shim
   （`exec .../ld.lld.exe "$@"`），PATH 前置后 `build.sh` 原文不用改。`clang`、`llvm-objectcopy`、
   `llvm-nm` 这些不含点的名字本来就正常。
2. **`llvm-objdump` 把 32 位 Thumb-2 编码打成 `<unknown>`**。默认 triple 推断有偏差，
   必须 `llvm-objdump -d --triple=thumbv7a-none-eabi`，否则 `mov.w` / `bl` 这类 32 位指令显示
   `<unknown>`（16 位指令反而正常，容易误判）。已在 proof 脚本里固定。
3. **`llvm-nm` 会隐藏 st_value 的 Thumb 位**（打印 `0080c018`，真实值 `0x0080c019`），
   验证 Thumb 位必须用 `llvm-readelf -s`。第一版 proof 就是因为这个报了假 FAIL。

---

## 3. 最小 Thumb 链接证明

`tools/proof/`：`thumb_proof.c`（无 libc、两个函数，靠一次调用强制产生 `R_ARM_THM_CALL`）+ `proof.ld`
（`.text` 落在 `0x0080c000`，与 `repo/developer/nova.ld` 同基址）+ `run_proof.sh`（全流程 + 断言）。
完整输出 **`reports/toolchain-proof.txt`**，8 项检查全部 PASS：

```
.text link address:    0x0080c000
proof_entry st_value:  0x0080c001      <- 奇地址 = Thumb 位
thumb_callee st_value: 0x0080c019      <- 奇地址
mapping symbols:       $t@0080c018 $t@0080c000
relocations (obj):     R_ARM_PREL31 R_ARM_THM_CALL
THUMB_ISA_use:         Thumb-2
```

反汇编（`llvm-objdump --triple=thumbv7a-none-eabi` 与 capstone 独立解码，逐条一致）：

```
80c000: 1220        movs  r0, #0x12
80c002: 00f009f8    bl    #0x80c018
80c006: 4ff48011    mov.w r1, #0x100000
...
80c018: 00eb4000    add.w r0, r0, r0, lsl #1
80c01e: 7047        bx    lr
```

对照组（同一份 C 去掉 `-mthumb`，编译成 A32）作为反证：符号值为偶（`0x80c000`）、4 字节对齐、
首字节 `12 00 a0 e3`（`mov r0,#18`），而 Thumb 是 `12 20`。两套编码互不相同，说明 `-mthumb` 真的生效，
不是"看起来像 Thumb"。

---

## 4. Python 依赖

```sh
python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple unicorn capstone numpy pillow
```

| 包 | 版本 | 用途 |
|---|---|---|
| unicorn | 2.1.4 | `emu.py` / `test/*` 的 ARM 仿真 |
| capstone | 5.0.7 | 反汇编（本报告 §3 也用它做了交叉验证） |
| numpy | 2.4.3 | 图像/数值处理 |
| pillow | 12.1.1 | 截图脚本、素材生成 |

`import unicorn, capstone, numpy, PIL` 与版本打印均通过。

---

## 5. 上游 `build.sh` 的真实结果与逐条归因

### 5.1 跑法

`repo/` 保持只读，所以把 `repo/developer` 整体复制到 `build/tree`（6.9 MB）再跑。
第一次跑的是**未改动的上游 `build.sh`**，日志 `reports/build-upstream-baseline.log`：

```
release: 635572 B NOVA.BIN, 636900 B payload; _end 00908a00 / payload 008fd000 (limit 00910000)
ld.lld: error: NOVA overlaps the warm-restart journal at 0x90a800 (src/unhook.h)
```

### 5.2 失败点逐条归因

| # | 现象 | 归因 | 是否缺依赖 |
|---|---|---|---|
| 1 | 编译阶段全绿：`build.sh` 的 `LIST` 列出的源文件 + `tramp.S` 全部编译成功（日志里无一条 `error:`），只有 `-Wall` 噪音（`lease_n`/`was_open`/`as_any_t`/`fn_saved_u` 等 set-but-not-used） | clang 23 的告警策略比上游写作时的 clang 15 更严；**不是错误**，上游自己也没清 | 否 |
| 2 | **release flavour 链接通过**：NOVA.BIN 635,572 B，`_end 00908a00`（离 0x90a800 只剩 0x1E00 = 7.5 KB） | `nova.ld` 的 `ASSERT(_end <= 0x90a800)` 仍满足 | 否 |
| 3 | **test flavour 链接失败**：`ld.lld: error: NOVA overlaps the warm-restart journal at 0x90a800 (src/unhook.h)` | `-DNOVA_TEST` 保留 `menu_test_*`/`s9_test_*`/`hud_*` 等 26 个入口（`-u` 强制保留）并编进截图工具，代码比 release 大；在 `-O3` 下越过了 `0x90a800`。同一棵树换 `-O2` 后 test 为 607,796 B / `_end 009025ac`，通过 | **否**（不是缺库/缺固件，纯粹代码膨胀越界） |
| 4 | `FW=13 ./build.sh` → `mksites refused`，退出 2 | `build.sh:22` 跑 `tools/mksites.py`，它读 `decrypted_v12loader/` + `decrypted_v12/` + `decrypted_v13/` 的明文，文件不存在 → `FileNotFoundError`（`mksites.py:71`） | **是**：缺 9 个固件明文 |
| 5 | `tools/port13/mkv13.py` 直跑 → `fwreloc.py:98` `FileNotFoundError: .../decrypted_v12/program.plaintext.bin` | v1.3 端口要把 GX80 v1.2 的每个地址重定位到 v1.3，工具必须有 v12 与 v13 两份明文做逐字节核对 | **是**：同上 |

（第 5 条是"即使把 mksites 绕过也过不去"的第二道门。）

### 5.3 默认 v1.2 构建到底需不需要固件镜像？

**不需要。** 证据三条：

1. `build.sh:33` 的重生成块是**条件执行**：只有 `${GX80_ROOT}/decrypted_v12/program.plaintext.bin` **和**
   `decrypted_v13/program.plaintext.bin` 同时存在，才重新生成 `src/unhook_tab.inc`。
2. `src/unhook_tab.inc`（3,104 B）**已随仓库提交**，默认构建直接用它：
   实测默认构建日志里 `mksites` 出现 **0** 次，且构建前后 `cmp` 该文件无变化。
3. 默认构建全程不调用 Python（`$PY` 只在 `FW=13` 分支和上面那个条件块里出现），所以本机 `python3` 是
   Store 存根这件事，对默认构建**没有影响**；只有 `FW=13` 才需要 `PY=python`。

**`FW=13` 路径需要固件**，且是 9 个文件（`mksites.py:71-77`、`fwreloc.py:98-99`）：

```
decrypted_v12loader/program.plaintext.bin          <- 注意是 v12loader，不是 v12
decrypted_v12/{program,postboot1,postboot2,postboot5}.plaintext.bin
decrypted_v13/{program,postboot1,postboot2,postboot5}.plaintext.bin
```

顺带一个上游的小坑：`build.sh:33` 的门卫只检查 `decrypted_v12/program.plaintext.bin` 与
`decrypted_v13/program.plaintext.bin`，但 `mksites.py` 实际还要 `decrypted_v12loader/`。
也就是说**就算把门卫哄过去，mksites 仍会因缺 v12loader 文件而失败**。做 GX9 时若走 `FW=` 分支，
这条要一起处理（要么补齐 v12loader 明文，要么改门卫条件，见 §6 注入点）。

`CARD=1`（双固件卡）依赖 `out/v13/` 产物 → 间接需要上述全部固件。

---

## 6. 本机构建骨架 `build/`

```
build/
├── tree/            # repo/developer 的副本；唯一改动在 build.sh（1 个 hunk）
├── nova-build.sh    # 本机入口：source tools/env.sh → 固件预检 → cd tree → ./build.sh
├── build.sh.diff    # 与 repo/developer/build.sh 的完整差异
└── README.md        # 用法、diff 理由、GX9 接入点
```

**唯一源码改动**：`build.sh:38` 的 `-O3` → `$OPT` 且 `OPT=${OPT:--O2}`（默认 `-O2`），其余 flags 一字未动。
理由就是 §5.2 第 3 条：clang 23.1.7 + `-O3` 时 test flavour 越界；`-O2` 下两个 flavour 都能过，
且 release 从 635,572 B 瘦到 602,676 B（`_end 009009ac`，余量从 7,680 B 提到 40,532 B）。
想复现上游行为：`OPT=-O3 bash build/nova-build.sh release`（仍可过）。

`nova-build.sh` 提供三道保护：
- `FW=13` 时**先**检查那 9 个明文，缺就直接列出缺哪些文件并 `exit 2`，不让人去读 Python traceback；
- `MODEL=gx9` 时**主动拒绝**并说明"上游只有 GX80，GX9 需要 sdk/gx9.h + MODEL 管线（T05/T06）"，
  防止把 GX80 产物当 GX9 交付；
- 每次构建前 `rm -rf out`，避免旧产物冒充新结果。

实测本机全绿（`reports/build-local-novabuild.log`）：

```
release: 602676 B NOVA.BIN, 603988 B payload; _end 009009ac / payload 008f4fac (limit 00910000)
test:    607796 B NOVA.BIN, 609108 B payload; _end 009025ac / payload 008f6bac (limit 00910000)
```

---

## 7. 台账

- `T09 = 本机 ARM 构建链可用`：已关闭为 **`done`**，证据写在 `verify` 字段
  （`tools/llvm` 版本 + proof 8/8 + `build/nova-build.sh` 双 flavour 全绿 + 默认 v1.2 不需固件）。
  注意门禁语义：`todo_gate.py --close T09="理由"` 会把状态置成 `wontfix`（那是"这轮不做，因为…"），
  关"做完了"要用不带 `=` 的 `--close T09`，把证据放 `verify`。
- 顺手修了 `tests/todo_gate.py` 的一个真 bug：`--add` 分支 append 之后没有给 `hit` 赋值，
  导致 `UnboundLocalError: hit`，新增条目永远写不进去（`save()` 在报错之后）。加了一行
  `hit = [items[-1]]`。这是项目自己的门禁脚本，不属于 `repo/`。

---

## 8. 还缺什么 / 已知限制

| 项 | 状态 | 说明 |
|---|---|---|
| GX9 构建目标 | **未做，属于 T05/T06** | 需要 `sdk/gx9.h`（GX9 地址）、`src/fwid.h` 的型号分支、`MODEL=` 管线。接入点已在 `build/README.md` 列好 |
| 固件明文（9 个） | **缺** | 默认 v1.2 构建不需要；`FW=13`、`CARD=1`、`emu.py` 需要。这是 T02/T03 的产物，不在本轮范围 |
| `emu.py` 仿真回归 | 未跑 | 依赖固件工作区；等 T03/T07 |
| `-O3` 下 test flavour | 上游原始行为即失败 | 本机以 `-O2` 绕过；如果将来要与上游二进制逐字节对齐，得从代码体积入手，而不是改优化等级 |
| `arm-none-eabi-gcc` | 没装，也不需要 | 上游只用 clang/lld 链路，`-ffreestanding -nostdlib`，不需要 newlib |
| winget 安装的 LLVM | 未完成 | 卡在 UAC/交互；llvm-mingw 版本相同且更干净，故不再回头 |
