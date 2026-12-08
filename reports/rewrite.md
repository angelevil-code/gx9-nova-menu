# GX9 源码地址重写报告（`port/gx9/rewrite_gx9.py`）

> 生成：2026-12-05T21:52:04（`build/gx9/rewrite_summary.json` 的 `generated_at`）
> 口径：本报告锁在一份 **输入快照** `build/gx9/inputs/` 上（sha256 见 §11）。`out/` 里的映射表在本轮
> 期间仍被并行 agent 更新，所以数字会随表变化 —— 用 §10 的命令对最新 `out/` 重跑即可。
> 铁律：`repo/` 只读；本工具只写 `port/gx9/rewrite_gx9.py`、`build/gx9/**`、`reports/rewrite.md`。

---

## 0. 一页纸结论

| 问题 | 结论 | 关键数字 |
|---|---|---|
| SDK/字面量门禁基线 | 与 payload-builder 的 `check_literals.py` 完全一致 | **992 处 / 760 个地址** |
| 760 个地址里能翻 | **100 个（13.2%）**，其中 **99 个把 `src/` 里的字面量彻底清零**，1 个（`0x182408`）代码里翻了但 `tramp.S` 的 `@` 注释里还留着 | 100 / 99 |
| 不能翻 | **660 个（86.8%）**：ram 383、code 122、data 73、postboot 46、settings 36 | 660 |
| 数量最大的缺口 | **RAM 383（58.0%）** | 383 |
| 投入产出最高的缺口 | **data 73 个里有 72 个落在两张连续静态 ROM 表**（`0x59xxxx` 51 个、`0x6bxxxx` 21 个）→ 一次整块匹配可解锁一片 | 72/73 |
| 默认行为 | **fail-closed**：`exit 2`，不产出树；清点结果、逐处报告照写 | exit 2 |
| `--allow-partial` 编译 | **通过**（0 error）：release 601,956 B / test 607,084 B；随后字面量门禁按设计 `exit 4` 拒绝发二进制 | 0 error |
| 表间冲突 | **3 个地址**两张 high/single 表给出不同 GX9 地址 → 拒绝，等人工裁决 | 3 |
| 树内实际改写 | **299 处 / 33 个文件**；逐行自检“非字面量文本一字未改”通过 | 299 |

---

## 1. 三级翻译怎么实现（以及为什么必须 fail-closed）

```
v1.2 字面量  ──addrmap_v12_v13.tsv 的 v13 列──▶  v1.3 地址  ──GX9 映射表(class=high|single)──▶  GX9 地址
   ↑ 917/917 都有 v13、全部 confidence=high              ↑ final / data_map / postboot_map* / hook_sites
```

- **清点**：直接 `import extract_addrs`（`repo/developer/tools/port13/extract_addrs.py`），复用它的
  `scan_file()` / `classify()` / `region()` / `strip()`，规则与上游 port13 一字不差，不是重写一套正则。
  范围就是任务书那四个根：`src/**`、`sdk/gx80.h`、`emu.py`、`test/**`（沿用上游对
  `src/fwid.h`、`src/fwdisp.c`、`test/fw/**` 的“版本无关”豁免）。
- **第一级**：`v12 → v13` 只认 `addrmap_v12_v13.tsv`；`v13` 空、或 confidence 不是 `high` → 拒绝（`L1_MISSING` / `L1_LOWCONF`）。
- **第二级**：**按 v1.3 地址查表**（`hook_sites.tsv` 的 `gx80_addr` 列按 `reports/hook-sites.md` §1 是 v1.3 地址；
  `data_map.tsv`、`gx9_addrmap_final.tsv` 都自带 `v13` 列；`postboot_map*.tsv` 若只有 v12 列，用第一级表归一化到 v13）。
  只有 `class ∈ {high, single}` 且 GX9 地址非 0 的证据才算数。
- **冲突**：两个可接受通道给出不同 GX9 地址 → 拒绝并列出双方（`CONFLICT`）。不静默挑一个。
- **Thumb 位**：字面量本身带 bit0（如 `0x164f83`）时，目标地址也 OR 1；`(0x…|1)` 写法只替换偶数基址。
- **形状保持**：沿用 `mkv13.py` 的 `fmt()`：保留 `0x`/`0X`、宽度、大小写、`u/U/L` 后缀。
- **写出前自证**：`verify_rewritten()` 逐文件逐行比对 `repo/` 与产物，要求“只有报告里那几行的字面量变了、
  非字面量文本完全相同、行数不变、每个新值等于 `fmt(old, mapped_gx9)`”，否则不发布。
- **默认拒绝就真的不产树**：先在临时目录里做，全部解析成功才原子换到 `build/gx9/tree/`；有未解析 →
  删除旧树（若带本工具的 `.gx9-rewrite.json` 标记）并 `exit 2`。

---

## 2. 两个清点口径，别混

| 口径 | 处数 | 地址数 | 说明 |
|---|---:|---:|---|
| **门禁口径**（`check_literals.py` 等价） | **992** | **760** | 只扫 `src/`、跳过 `fwid.h/fwdisp.c`、注释已剥、**字符串和 `.S` 的 `@` 注释没剥**、精确匹配 923 个地址 |
| **改写口径**（本工具，四个根） | **1812** | — | `src/**` + `sdk/gx80.h` + `emu.py` + `test/**`，含 `addr:*` 但不在 v12→v13 表里的 91 处（含 `emu.py` 的区域边界常量，不全是地址）与 gate 误报 |

改写口径 1812 处的去向：**299 改写 / 1492 拒绝 / 21 跳过**（跳过 = 16 处 `extract_addrs` 判为
`noaddr` 的常量 + 5 处注释里的 v1.2 证据；拒绝里含 15 处 `unhook_tab.inc` 的指令字、17 处 gate 误报）。

> 门禁口径的 992 里 **17 处不是地址出现**，而是文本：
> 10 处在 C 字符串里（`src/feat.c`、`src/g9_rating.c` 的报错文案），7 处在 `.S` 的 `@` 注释里（`src/tramp.S`）。
> `check_literals.py` 的 `strip_comments()` 不认 C 字符串也不认 `@`，所以**即使把所有真地址都翻完，这道门禁也过不去**（§9.2）。

---

## 3. 760 个地址：能翻多少、不能多少（按 region）

| region | 地址数 | 可翻 | 不可翻 | 可翻占比 | 不可翻里的证据（见 §4） |
|---|---:|---:|---:|---:|---|
| code（program_code） | 171 | 49 | 122 | 28.7% | 105 只有 final=REFUSE；4 hook=medium；6 hook=REFUSE；2 L1 缺失；3 冲突；2 gate 误报 |
| data（program_data） | 116 | 43 | 73 | 37.1% | 73 全是 `data_map=REFUSE` + `final=REFUSE` |
| settings（settings_ram） | 36 | 0 | 36 | 0% | 35 两表都 REFUSE；1 gate 误报 |
| ram | 383 | 0 | 383 | 0% | 381 只有 final=REFUSE；1 L1 缺失；1 gate 误报 |
| postboot（postboot1/2） | 54 | 8 | 46 | 14.8% | 41 `postboot_map_ghidra=REFUSE`；3 =medium；1 hook=medium+postboot=medium；1 gate 误报 |
| **合计** | **760** | **100** | **660** | **13.2%** | |

细节：100 个可翻地址里 **99 个 gate-clean**（`src/` 里一处不剩）；`0x182408` 在 `src/fw.c` 翻了 4 处，
但 `src/tramp.S:51` 的 `@ replaces "bl 0x3700f6" at 0x182408` 还在 → 门禁仍会看到它（§9.2）。

---

## 4. 拒绝证据：哪张表说了什么（决定下一步补哪张）

按“地址数”聚合每一处被拒的第二级证据（一个地址可能被多张表看过）：

| 证据组合 | 地址数 | 含义 / 该补谁 |
|---|---:|---|
| `gx9_addrmap_final=REFUSE` | **486** | 合并总表只有 REFUSE 行；大多是 code/ram |
| `data_map=REFUSE; gx9_addrmap_final=REFUSE` | **108** | data 73 + settings 35；data_map 看过但没到 high |
| `gx9_addrmap_final=REFUSE; postboot_map_ghidra=REFUSE` | **41** | postboot 函数匹配有行但被拒 |
| `gx9_addrmap_final=REFUSE; hook_sites=REFUSE` | 6 | hook 站点本身是 REFUSE |
| gate 误报（字符串 / `@` 注释） | 5 | 不是地址，不用补表 |
| `gx9_addrmap_final=REFUSE; hook_sites=medium` | 4 | 只差 medium→high |
| `L1: v1.2 地址不在 addrmap_v12_v13.tsv` | 3 | 917 表本身没收（SDK catalog 多出来的地址） |
| `gx9_addrmap_final=REFUSE; postboot_map_ghidra=medium` | 3 | 只差 medium→high |
| `CONFLICT`（final vs hook_sites） | 3 | 人工裁决（§5） |
| `gx9_addrmap_final=REFUSE; hook_sites=medium; postboot_map_ghidra=medium` | 1 | 差一档 |
| **合计** | **660** | |

---

## 5. 3 个冲突地址（必须人工裁决，工具拒绝改写）

| 地址（v1.2=v1.3） | final 表 | hook_sites | 出处 |
|---|---|---|---|
| `0x000a355c` | `0x03f6d448`（single，函数入口口径） | `0x03f6d5b4`（high，站点口径） | `src/native.c:40`、`emu.py:234/247/896` |
| `0x000be240` | `0x0400ea88`（single） | `0x0400ea8a`（high） | `src/feat.c:198/199/200`、`emu.py:1024` |
| `0x000e3b52` | `0x0403b572`（single） | `0x0403b9fa`（high） | `src/g9grain.c:127`、`emu.py:479` |

这三处的源码用法都是 **patch 站点**（`p_code_patch` / `UI_SITE` / blend 调用点），所以 `hook_sites` 的
“站点地址”很可能才是对的，而 `final` 给的是**函数入口**（两者相差 0x16c / 2 / 0x488 字节）。
但“很可能”不是证据：工具按铁律拒绝，等 hook-hunter / map 维护者裁决后把其中一个通道标成 high 即可解锁。

---

## 6. `--allow-partial` 编译验证：**通过**

```sh
$ PYTHONIOENCODING=utf-8 python port/gx9/rewrite_gx9.py --maps build/gx9/inputs --allow-partial
rewrite_gx9: ... inventory: 1812 literal(s) in scope, 299 rewrite / 1492 refuse / 21 skip
  check_literals-parity subset (src/ only): 992 literal(s) at 760 address(es) -> translatable 100, refused 660
  PARTIAL TREE (--allow-partial): ...\build\gx9\tree
  1492 unresolved literal(s) keep their GX80 v1.2 value.
  literal gate still sees 867 literal(s) at 661 address(es) -- it MUST refuse this tree
exit 0        # 产物已写出（NOT_FOR_DEVICE），是否可用由标记和门禁决定

$ sh port/gx9/build-tree.sh --tree build/gx9/tree
build-tree.sh: --tree mode: prepared tree ...\build\gx9\tree (no SDK/linker substitution)
build-tree.sh: ./build.sh 0x00a13000  (FW=12 OPT=-O2)
check_literals: 867 raw v1.2 literal(s) at 661 distinct address(es) remain
build-tree.sh: REFUSED -- the tree compiled but still contains raw v1.2 firmware addresses
exit 4
```

编译结果（`build/gx9-rewrite-build.log`）：

| flavour | NOVA.BIN | payload | `_end` / payload `_end` |
|---|---:|---:|---|
| release | 601,956 B | 603,268 B | `0x00b077ac` / `0x00b07bac` |
| test | 607,084 B | 608,396 B | `0x00b093ac` / `0x00b097ac` |

`grep -cE '\berror:' build/gx9-rewrite-build.log` → **0**；两个 flavour 都低于 memplan `slot_end 0xB33000`。
产物带 `NOT_FOR_DEVICE` / `GX9_UNRESOLVED.tsv` / `.gx9-rewrite.json`，`build.sh` 顶部会打印
`GX9-PARTIAL TREE: NOT FOR DEVICE ...`。

**结论**：改写机制（文本替换、Thumb 位、格式、链接脚本、编译）是通的；挡住的只有**证据**，不是代码。

---

## 7. 与 `port/gx9/build-tree.sh` 对接

只加了一个入口参数（任务书允许的那一种），**默认路径的行为一行未变**（实测 `--prepare` 仍是 exit 0、189 文件）：

```sh
sh port/gx9/build-tree.sh --tree build/gx9/tree   # 构建 rewrite_gx9.py 产出的树
sh port/gx9/build-tree.sh --prepare               # 老路径，实测 exit 0（189 文件）
```

- `--tree DIR` 跳过“生成 SDK 头 / 复制 repo / 替换 sdk+gx9.ld”，直接做 **同样的第 4、5 步**：`./build.sh` +
  `check_literals.py` 门禁，并在构建前用 `out/gx9_memplan.json` 校验树内两个 `.ld` 没漂。
- 为什么不能走默认路径：默认路径会把 `port/gx9/sdk/gx9.h`（含 19 条 `#error`）覆盖到 `sdk/gx80.h`，
  而重写树自带**已翻译的 `sdk/gx80.h`**（15/15 SDK 入口都解析到 GX9），覆盖就编译不过了。
- 注意：`build-tree.sh` 默认路径和 `build-gx9.sh` 都会 `rm -rf build/gx9`，会把 `build/gx9/tree`、
  `REWRITE_REPORT.tsv`、`inputs/` 一起清掉 —— 刷新后重跑一次 `rewrite_gx9.py` 即可（一条命令，§10）。

---

## 8. 下一步补哪张表（按 ROI 排）

| 优先级 | 目标 | 能解锁 | 依据 | 怎么做 |
|---|---|---:|---|---|
| **1** | `data_map.tsv` 扩到两张连续静态 ROM 表 | **72 / 73** | data 拒绝地址里 `0x59xxxx` 51 个 + `0x6bxxxx` 21 个；`0x59xxxx` 是 `src/pstyle.c` 的 `rom_desc` 表（0x5995e8 起），`0x6bxxxx` 是 4K 24p 时序记录 | 用 data-map 现有的 48B 块 + pointer-mask 方法，但**以“整张表”为单位**匹配（表内相对偏移 + 表头指纹），一次匹配解锁整片，而不是逐地址 |
| 2 | `postboot_map_ghidra.tsv` 提档 | ~46 | 41 条 REFUSE、3 条 medium；`postboot_map.tsv` 仍缺 | postboot1 只有“上下文窗口逐指令比对”这一条路；把 medium 的窗口从 ±4 扩到 ±8 并加“调用者一致”再判 |
| 3 | `settings_ram` 一块 | **34 / 36** | 34 个都在 `0x0004xxxx`，是 EEPROM 设置块的固定偏移 | 若 GX9 的设置块布局未变（同一 Venus 平台），用 1 个已 high 的设置字做锚点即可整块声明；否则必须逐项证据 |
| 4 | `ram`（最大）383 | 0 → ? | 288 个在 `0x1dxxxxx`（`0x01d00000..0x01dfffff`，natmenu/UI 结构）、69 个在 `0x1fxxxxx`（固件数据的 live copy） | **这不像“缺一张表”**：这些是运行期 RAM 单元（union 表全 REFUSE 是对的）。静态映射不可信，应该走“先映射其所在函数 → 在 GX9 反汇编里读该指令的操作数”，或运行期按签名自找。**不建议**把它当普通 addrmap 硬补 |
| 5 | `code` 122 | 122 | 105 只有 final=REFUSE，地址分散在 0x23/0x3b/0x3a/0x21/0x2d… 无成块规律 | Ghidra 反编译 C 做语义匹配（`semantic-matcher` 路线）。现状 `out/semantic_map.tsv` 184 行里只有 **2 个** high 落在本报告的 code 拒绝集上，性价比低，要换方法而不是调阈值 |
| 6 | `hook_sites` 的 4 个 medium | 4 | `key_site`/`ip_site`/`grain_stub_a`/`movie_auto_iso_cap` | 都是“寄存器/指令形态变了”，需要人工复核 4 字节 |

一句话：**如果只补一张表，补 data 的两张连续表（+72）；想要数量最大，得换掉 RAM 的“静态映射”思路，而不是再画一张表。**

---

## 9. 残余风险（都已量化，别当已解决）

### 9.1 `enc`（原始字节/指令字）无法在没有明文的情况下识别
`extract_addrs.find_encodings()` 需要 v1.2/v1.3 明文（`repo/decrypted_v12|v13`，本机没有）。本工具因此
**不做 enc 重取**，只做地址翻译，并把以下情况明确拒绝而不是猜：

- `src/unhook_tab.inc`：68 个 patch 站点的原始指令字表（`UNHOOK_O[]`），其中 15 个字面量恰好等于 v1.2 地址
  （如 `0x01d22594` 是指令字，不是指针）。**这张表必须用 GX9 的字节重新生成**（`mksites9`，68 站点），
  工具把它整文件标成 `ENC_TABLE` 拒绝。
- `src/theme2_layout.inc`：`extract_addrs` 自带 `{addr, stock, new, flag}` 规则，只改第 1 列地址；
  `stock/new` 两个字保持原样（这是对的：它们是 GX80 的指令字）。
- 其它文件里“长得像地址的指令字”：只有在**有 high/single 映射**时才会被改写；没有映射的一律拒绝。
  这是 fail-closed 的代价，也是唯一的诚实做法。
- **注释里的地址不改写**（5 处标 `COMMENT_TEXT`）：`extract_addrs.asm_strings()` 会从原始文本
  （**包括 `/* */` 注释内部**）把带引号的 asm 片段重新当成代码，`src/native.c:36/83`、`src/natmenu.h:35`、
  `src/g9grain.c:109`、`src/g9grain.h:7` 就属于这种。本工具用 comment-only 扫描排除它们：门禁本来也剥注释，
  跳过不影响门禁，反而保住了“v1.2 原始反汇编”的证据文案。

### 9.2 门禁本身有 17 处误报 → 完整树也过不了 `check_literals.py`
`check_literals.py` 只剥 C 注释、不剥字符串，也不认汇编 `@`：

```
$ python - <<'PY'   # 摘自 REWRITE_REPORT.tsv
rows=[r for r in csv.DictReader(open('build/gx9/REWRITE_REPORT.tsv'),delimiter='\t') if r['reason']=='GATE_ONLY']
len(rows) -> 17   # {'.c':10, '.S':7};  src/feat.c:416-418, src/g9_rating.c:359/362, src/tramp.S:6/17/21/51
PY
```

后果：其中 **5 个地址**只以文本形式存在（不翻也不需要翻），另有 **1 个已翻译地址**（`0x182408`）
在 `tramp.S:51` 的 `@` 注释里仍被门禁看到；`0x966d08` 只在注释里出现，`src/` 里本来就没有它的可翻出现
（它在 `emu.py`/`test/` 里被改写）。**要让完整树过门禁，得先修门禁**（剥 C 字符串 + 认 `@` 注释），或者改写
这几行注释；本工具不越权改门禁，也不改注释（注释是有价值的证据）。

### 9.3 `--allow-partial` 编译通过 ≠ 19 个 SDK 入口已解决
重写树不生成 `port/gx9/sdk/gx9.h`，而是用自己翻译过的 `sdk/gx80.h`；payload-builder 那份
**19 条 `#error` 在这里不会触发**，所以 partial 能编译。那 19 个入口在 partial 里仍是 v1.2 地址 ——
这正是 `NOT_FOR_DEVICE` 的意义。**不要把“编译通过”读成“19 个符号解决了”。**

### 9.4 `emu.py` / `test/**` 被改写了，但没有被编译/运行验证
它们是开发工具（不是 payload），299 处里有一部分落在这些文件。C 侧由 clang 验证；Python 侧只做了
“只改字面量”的逐行自检，没有跑 emu 回归（需要 GX9 明文段 + 基址切换，属于下一步）。

### 9.5 共享目录
`build/gx9` 同时是 `build-tree.sh` / `build-gx9.sh` 的 `TREE`，两者都会 `rm -rf`。本报告/树/输入快照都在
这个目录下，**刷新构建树后要重跑 `rewrite_gx9.py`**。

---

## 10. 复现命令（每个数字都能指回一条命令）

```sh
cd nova-gx9
export PYTHONIOENCODING=utf-8

# 0) 门禁基线 992 处 / 760 地址（payload-builder 的原始口径）
python port/gx9/check_literals.py --tree build/gx9 --report out/gx9_sdk_report.json
#    -> "992 raw v1.2 literal(s) at 760 distinct address(es) remain"

# 1) 全部清点 + 覆盖率（本报告 §2/§3/§4 的数字），不写树；只写 rewrite_check.*，不动产物 summary
python port/gx9/rewrite_gx9.py --check --maps build/gx9/inputs
#    -> "992 ... -> translatable 100, refused 660" 以及逐 region 表

# 2) 任何单个数字（都来自同一份 summary）
python -c "import json;s=json.load(open('build/gx9/rewrite_summary.json'));
c=s['stats']['canonical'];
print({k:c[k] for k in ('literal_occurrences','distinct_addresses','translatable_addresses','gate_clean_addresses','refused_addresses')});
print(c['by_region']); print(c['refusal_evidence']); print(c['refusal_by_region'])"

# 3) 逐处报告（1812 行：file/line/region/原值/v13/GX9/class/通道/决定/原因）
head -3 build/gx9/REWRITE_REPORT.tsv

# 4) 默认 fail-closed：exit 2 且不产树
#    （注意：它会删掉现有 partial 树——这是 fail-closed 语义；要留着就先跑第 5 条）
python port/gx9/rewrite_gx9.py --maps build/gx9/inputs ; echo "exit=$?"
#    -> REFUSED -- 1492 unresolved literal(s); no tree produced.  exit=2

# 5) 编译验证（NOT_FOR_DEVICE）
python port/gx9/rewrite_gx9.py --maps build/gx9/inputs --allow-partial    # exit 0
sh port/gx9/build-tree.sh --tree build/gx9/tree ; echo "exit=$?"          # exit=4
grep -E 'B NOVA.BIN' build/gx9-rewrite-build.log
grep -cE '\berror:' build/gx9-rewrite-build.log                           # 0

# 6) 门禁在 partial 树上还剩多少
python port/gx9/check_literals.py --tree build/gx9/tree --report out/gx9_sdk_report.json
#    -> "867 raw v1.2 literal(s) at 661 distinct address(es) remain"

# 7) 只改字面量的自检（工具内置，产物 summary 里为 true / problems 0）
python -c "import json;print(json.load(open('build/gx9/rewrite_summary.json'))['verification'])"

# 8) 对最新 out/ 重跑（表还在被别的 agent 更新时）
python port/gx9/rewrite_gx9.py --check            # --maps 默认就是 out/
```

---

## 11. 产物与输入快照

| 产物 | 说明 |
|---|---|
| `port/gx9/rewrite_gx9.py` | 本工具（清点 → 三级翻译 → 报告 → 树；`--check` / `--allow-partial`） |
| `build/gx9/REWRITE_REPORT.tsv` | 1812 行逐处报告（列：`file line col loc kind region orig v13 gx9 class channel decision reason detail`） |
| `build/gx9/rewrite_summary.json` | 全部数字 + 输入 sha256 + 自检结果（来自最后一次真实运行） |
| `build/gx9/rewrite_check.tsv` / `rewrite_check.json` | `--check` 专用的清点结果；不覆盖上面两份产物 |
| `build/gx9/tree/` | 当前是 **partial 树**（299 处改写；660 个地址 / 1492 处未解析保留原值；带 `NOT_FOR_DEVICE`） |
| `build/gx9/inputs/` | 本报告锁定的输入快照（对最新表重跑请改回 `--maps out`） |

输入快照（`build/gx9/inputs/`，sha256 前 16 位；完整值在 `rewrite_summary.json.inputs`）：

| 文件 | 字节 | sha256[:16] |
|---|---:|---|
| `addrmap_v12_v13.tsv`（快照自 `repo/developer/tools/port13/`，第一级） | 201,530 | `3ca6813b5a2bc7f1` |
| `gx9_port/gx9_addrmap_final.tsv` | 55,146 | `6b6983222d948369` |
| `gx9_port/gx9_addrmap_union.tsv` | 82,373 | `42b06059e2a90c88` |
| `data_map.tsv` | 34,117 | `fd42bd49d3e436d9` |
| `hook_sites.tsv` | 6,145 | `9df432d90a032e80` |
| `postboot_map.tsv` | — | **缺失** |
| `postboot_map_ghidra.tsv` | 19,715 | `21249f6536f7b4ea` |
| `equivalents.json` | 1,767 | `d9e809341c61cb77` |
| `lfr_anchors.tsv` | 35,005 | `c82f5c876dc7e904` |
| `gx9_sdk_report.json` | 25,571 | `8690116b2e3bf6b4` |
| `out/gx9_memplan.json` | 17,312 | `7d610ab6a9cd0a46` |
| `extract_addrs.py` | 15,698 | `f36fa4ede103d1d8` |

两条校验通道（报告不单靠它们，但值得记）：

- `equivalents.json`：**10/10** 个 `dst` 都出现在被接受的 GX9 映射里（名字级一致）。
  但它的 `src_func`（如 `fs_open` = `0x31784c`）既不是源码头里的 v1.2 `0x31777c`，也不是第一级表给的
  v1.3 `0x317850`，所以**不能按地址拿它查字面量**，只能做交叉校验。
- `lfr_anchors.tsv`：163 条锚点 / 73 条 verified，与本报告的 **155** 个已接受 GX9 地址 **0 命中** ——
  锚点集中在 boot/update/服务路径，和 NOVA 的 hook 目标不是同一批，属正常。

---

## 12. 工具接口（速查）

```
python port/gx9/rewrite_gx9.py [--check] [--allow-partial]
        [--repo repo/developer] [--maps out|build/gx9/inputs]
        [--out-tree build/gx9/tree]
        [--report build/gx9/REWRITE_REPORT.tsv]
        [--summary build/gx9/rewrite_summary.json]
exit 0 = 完整树 / --check / --allow-partial 已产出（看 NOT_FOR_DEVICE）
exit 1 = 输入错误；exit 2 = fail-closed 拒绝（不产树）
```
