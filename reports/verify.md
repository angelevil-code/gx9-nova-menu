# NOVA-GX9 验收台运行报告

> 工具：`port/gx9/verify.py`（一条命令）
> 快照：**2026-12-05 23:39:29**（映射仍在并行更新，见 §4）
> 命令：`python port/gx9/verify.py`（含 `tests/run_checks.py`，总耗时 104.0 s）
> 退出码：**1**（有 FAIL）
> 本报告只写 `port/gx9/verify.py`、`reports/verify.md`，以及 `tests/run_checks.py` CHECKS 里的一行；其它文件均只读。

---

## 1. 怎么跑

```bash
cd nova-gx9
python port/gx9/verify.py                  # 默认：打印一张表 + 明细（全量套件，约 105 s）
python port/gx9/verify.py --no-suite       # 跳过 M8（约 0.5 s）
python port/gx9/verify.py --json           # 机读 JSON（不打印表格）
python port/gx9/verify.py --rerun-audit    # 强制实跑 map_audit.py（通常 >3 分钟）
```

退出码约定：**全 PASS = 0；有 FAIL = 1；无 FAIL 但有 WARN/SKIP = 2**。
所有数字都在运行时从产物重新计算，没有硬编码；缺输入时写 `SKIP` 并给出原因，不冒充 PASS。

---

## 2. 本次真实运行输出

```text
NOVA-GX9 验收台  2026-12-05 23:39:29
项目: D:\deepseek-harness\default-workspace\nova-gx9

+----+----------+-----------------------------+---------------------------------+------+
|  # | 指标     | 数值                        | 阈值                            | 结果 |
+----+----------+-----------------------------+---------------------------------+------+
| M1 | 固件解密 | 36/36 节; 不变量 17/17      | 节数一致 + 不变量全过 (17/17)   | PASS |
| M2 | 地址映射 | 279/917 = 30.4%             | PASS>=90% / WARN>=50%           | FAIL |
| M3 | SDK 解析 | #error 2/43 = 95.3%         | 0 error PASS / >=90% WARN       | WARN |
| M4 | 字面量   | 811 处 / 640 地址           | 0 PASS / <=10 处 WARN           | FAIL |
| M5 | 构建状态 | error:20; entry 无; 产物 无 | 0 error + entry 存在 + 产物受控 | FAIL |
| M6 | 图谱审计 | 96.3% (26/27), 样本 10.1%   | PASS>=90% 且样本>=30 / FAIL<60% | SKIP |
| M7 | 真机证据 | 37 block / 70 轮            | >=16 block 且 >=10 轮 PASS      | PASS |
| M8 | 测试套件 | 6 PASS / 1 FAIL / 0 SKIP    | 0 FAIL（报各项计数）            | FAIL |
+----+----------+-----------------------------+---------------------------------+------+

指标明细
  M1 固件解密  [PASS]  129 ms
      out/gx9_dec: 36 个 .bin，合计 102,534,144 B；toc summary.sections=36，payload_bytes=102,534,144 B
      kit/gx9info.py verify fw/GX9__V15.bin: 退出码 0，17 PASS / 0 FAIL（17/17 checks passed -> OK）
      节数一致，且总字节数与 toc payload_bytes 相等
  M2 地址映射  [FAIL]  2 ms
      已定 = class high/medium（有具体 GX9 地址）；REFUSE 计为未定。
      region 明细：
        code     148/261 = 56.7%
        data     101/117 = 86.3%
        postboot  28/73  = 38.4%
        ram        0/423 = 0.0%
        settings   2/43  = 4.7%
      原始 region 行数: postboot1=59, postboot2=14, program_code=261, program_data=117, ram=423, settings_ram=43
  M3 SDK 解析  [WARN]  1 ms
      gx9.h 条目: FW()=36 + #error=2 + static 定义=5 = 43；解析率 41/43 = 95.3%
      out/gx9_sdk_report.json: entries=43, resolved=41, unresolved=2
  M4 字面量  [FAIL]  273 ms
      扫描 82 个文件；地址宇宙 923；退出码 1（1 = REFUSED）
      命令: python port/gx9/check_literals.py --tree build/gx9/tree
  M5 构建状态  [FAIL]  36 ms
      build/gx9-build.log: 20 行 'error:'，4 个唯一 #error 消息: gx9 unresolved: memmode_word (gx80 0x3c5b1f4) -- union class REFUSE (ram): no GX9 equivalent, gx9 unresolved: pget_mpl (gx80 0x2ea1c) -- union class REFUSE (program_code): no GX9 equivalent, gx9 unresolved: quality_list (gx80 0x1d2100c) -- missing from union map and equivalents.json, gx9 unresolved: touch_scan (gx80 0x3700f6) -- union class REFUSE (program_code): no GX9 equivalent
      产物: build/gx9 下无 NOVA.BIN / GX80LDR_nova.BIN（fail-closed 生效：构建失败不产出）
      nova_entry: 缺失；build\gx9\tmp.74ue55s32h\nova.elf: 无 nova_entry；build\gx9\tree\tmp.aygqq7qfeo\nova.elf: 无 nova_entry
      中间件: 2 个 nova.elf（tmp 目录，非发布产物）
      [info] 2 个构建输入晚于日志（日志 22:39:12 只是快照，非当前树的最新构建结果）
  M6 图谱审计  [SKIP]  0 ms
      调用边一致率 96.3% = 26/27 对；审计样本覆盖 27/267 = 10.1%
      缓存: out/gx9_port/map_audit.json；map mtime=2026-12-05 23:35:13，audit mtime=2026-12-05 23:32:03
      [SKIP] 审计 JSON 早于当前映射，缓存数字不能代表现状；实跑 map_audit.py 超过 3 分钟预算，可用 --rerun-audit 强制实跑
  M7 真机证据  [PASS]  7 ms
      out/ram_reads: 37 个 .bin，合计 37,888 B
      out/ram_snap/live: 70 轮 s*/ 目录；每轮 block 数 min=18 max=18，共 1260 个文件
      最新采集时间: 2026-12-05 23:03:50
  M8 测试套件  [FAIL]  103510 ms
      python tests/run_checks.py: 6 PASS / 1 FAIL / 0 SKIP，103.5s，退出码 1
      逐项: kit.selftest=PASS；upd.containers=PASS；aes5.vectors=PASS；mapgen.gm1-gm5=PASS；memplan.gx9=PASS；gensdk.failclosed=PASS；gx9.verify=FAIL

汇总: 2 PASS / 1 WARN / 4 FAIL / 1 SKIP （耗时 104.0s） -> 退出码 1
结论: 有指标 FAIL，移植未达验收线
```

---

## 3. 指标定义、数据来源与阈值

| # | 指标 | 实时数据来源（每次重算） | 阈值 | 本次 |
|---|---|---|---|---|
| M1 | 固件解密 | `reports/gx9_toc.json` 的 `summary.sections` / `payload_bytes`；`out/gx9_dec/*.bin` 数量与字节和；`kit/gx9info.py verify fw/GX9__V15.bin` 的 `[PASS]/[FAIL]` 行 | 节数一致且不变量全过 = PASS；节数一致但字节和不符 = WARN；缺产物/超时 = SKIP；节数不符或不变量 FAIL = FAIL | **PASS** 36/36，17/17 |
| M2 | 地址映射 | `out/gx9_port/gx9_addrmap_final.tsv` 逐行 `region` + `class`；`已定 = class ∈ {high, medium}`（等价于 `gx9` 非 0），`总数 = 该 region 全部行` | 总覆盖率 ≥90% = PASS；≥50% = WARN；<50% = FAIL | **FAIL** 279/917 = 30.4% |
| M3 | SDK 解析 | `port/gx9/sdk/gx9.h` 中 `FW(`、`#error`、`static` 三类条目；并用 `out/gx9_sdk_report.json` 的 `totals` 交叉核对 | `#error=0` = PASS；解析率 ≥90% = WARN；<90% = FAIL | **WARN** 2/43 = 95.3% |
| M4 | 字面量残留 | 实跑 `port/gx9/check_literals.py --tree build/gx9/tree`，解析 "N raw ... at M distinct address(es)" | 0 处 = PASS；1–10 处 = WARN；>10 处 = FAIL；脚本异常 = SKIP | **FAIL** 811 处 / 640 地址 |
| M5 | 构建状态 | `build/gx9-build.log` 的 `error:` 计数；`build/gx9/**/nova.elf` 用 `tools/llvm/bin/llvm-nm.exe` 查 `nova_entry`；扫描 `NOVA.BIN` / `GX80LDR_nova.BIN` | 0 error + `nova_entry` 存在 + 产物存在 = PASS；0 error 但无产物 = WARN；有 error / 入口缺失 / 有 error 却有产物（fail-closed 失效）= FAIL | **FAIL** error:20，入口缺失，无产物 |
| M6 | 图谱审计 | 读 `out/gx9_port/map_audit.json` 的 `rate/checked/consistent/pairs`，并与当前映射的 mtime 比对新鲜度 | 一致率 ≥90% 且样本 ≥30 对 = PASS；60–90% 或样本 <30 = WARN；<60% = FAIL；缓存早于当前映射/缺失 = SKIP | **SKIP** 96.3% (26/27)，缓存早于映射 |
| M7 | 真机证据 | `out/ram_reads/*.bin` 数量与字节和；`out/ram_snap/live/s*/` 轮数及每轮 block 数 | ≥16 个 block 且 ≥10 轮 = PASS；否则 WARN；完全无数据 = SKIP | **PASS** 37 block / 70 轮 |
| M8 | 测试套件 | 实跑 `tests/run_checks.py`（`PYTHONIOENCODING=utf-8`、`NOVA_VERIFY_IN_SUITE=1`，超时 170 s），解析汇总行 | 0 FAIL 且 ≥1 PASS = PASS；任一 FAIL = FAIL；0 PASS 且 0 FAIL = WARN；超时/无汇总 = SKIP | **FAIL** 6 PASS / 1 FAIL / 0 SKIP |

### 阈值理由（逐项）

- **M1（固件解密）**：解密是全部工作的前提，没有“差不多”。节数必须与 TOC 的 `record_count` 完全一致，且 `gx9info.py verify` 的 17 条容器不变量全部 PASS 才算过。字节和相等是额外核对（本次 102,534,144 B = `payload_bytes`）。
- **M2（地址映射）**：`已定` 只认 `high`/`medium`——即映射表里给出了具体 GX9 地址；`REFUSE` 行保留 0 地址，不能算已定。90% 是验收线（剩余 <10% 时可以逐条人工兜底），50% 是“过半可继续”的警告线。本次 30.4% 低于 WARN 线。
- **M3（SDK 解析）**：`#error` 是 fail-closed 契约，只要有一个就构建不出 payload。因此 0 个才 PASS；≥90%（43 条里最多 4 条未解析）给 WARN；再低就是 FAIL。本次 2 条未解析（touch_scan / memmode_word），95.3% 落在 WARN。条目数用 `FW()` + `#error` + 顶层 `static` 定义三类相加，并与 `gx9_sdk_report.json` 的 `entries=43` 交叉核对。
- **M4（字面量残留）**：这是最硬的 fail-closed 门。任何一条裸 v1.2 地址都会让 payload 指向 GX80 镜像，所以 0 才 PASS；1–10 条当作“少量笔误”给 WARN；上量即 FAIL。本次 811 处 / 640 地址，直接 FAIL。
- **M5（构建状态）**：三个条件分开看：① `error:` 必须为 0；② 链接产物必须有 `nova_entry` 入口（否则镜像不可执行）；③ 失败时不得留下发布产物（fail-closed）。有 error 但产物还在，说明 fail-closed 失效，必须 FAIL。本次 20 行 error、`nova_entry` 缺失、无 `NOVA.BIN`——失败本身正确，但移植未过。另：日志 mtime 22:39 早于当前树/头文件（23:35），所以日志里的 4 个唯一消息（含已解决的 pget_mpl、quality_list）是旧快照，验收台会在明细里标注。
- **M6（图谱审计）**：`map_audit.py` 的结构不变量是“调用边一致率”，脚本自身的门槛是 60%。验收台把 PASS 提到 90%，并要求至少 30 对样本，避免“14/14=100%”这种小样本假象。缓存 JSON 早于当前映射时，数字不能代表现状，写 SKIP 而不是 PASS——这是本次 23:39:29 快照的状态（审计 23:32:03，映射 23:35:13）。
- **M7（真机证据）**：`out/ram_reads` 是逐 block 的真实读取，`out/ram_snap/live` 是轮询快照。16 个 block（>64 KiB 原始窗口）+ 10 轮，是最低限度的“可复核证据量”；不足给 WARN，完全没采到写 SKIP。
- **M8（测试套件）**：以 `tests/run_checks.py` 的汇总行为准，0 FAIL 才 PASS。本次原 6 项全 PASS，第 7 项 `gx9.verify` 因 M2/M4/M5 失败而 FAIL——这是验收台作为门禁的预期行为，不是套件本身坏了。

---

## 4. 已知限制与运行注意

1. **映射在并行更新**：本次快照的 `gx9_addrmap_final.tsv` mtime 是 23:35:13，23:39:29 运行读到 279/917；报告里所有 M2 数字都以该次读取为准。重跑会得到更新后的值，不需要改任何代码。
2. **M6 读缓存而不是实跑**：`map_audit.py` 要扫描两份 program 镜像并做函数轮廓，实测 >3 分钟，超出“一条命令 3 分钟”预算。验收台默认读 `out/gx9_port/map_audit.json`，并比较它与映射文件的 mtime；缓存旧了就写 SKIP。需要强制实跑时用 `--rerun-audit`（会重写该 JSON，属于用户显式动作）。
3. **M8 的耗时**：全量套件本次 103.5 s（含 `memplan.gx9`），加上其它指标总耗时 104.0 s，仍在 3 分钟内；若机器更慢超过 170 s，M8 会自动写 SKIP 并说明超时。
4. **控制台编码**：直接 `python tests/run_checks.py` 在 GBK 控制台会因为说明文字里的 `↔` 触发 `UnicodeEncodeError`（这是原有脚本的已知问题，本次未改其逻辑）。验收台调用套件时强制 `PYTHONIOENCODING=utf-8`；作为 CHECKS 条目被套件调用时，verify 用 `--gbk` 输出，因为 `run_checks.py` 用系统代码页（cp936）严格解码子进程 stdout。
5. **本次改动范围**：只新增 `port/gx9/verify.py`、`reports/verify.md`，并在 `tests/run_checks.py` 的 `CHECKS` 列表末尾加了一行（见 §6）。

---

## 5. 最该优先补的三项

1. **RAM 423 + settings 43 共 466 个地址（占全部 917 的 50.8%），目前只有 2 个已定**
   这是覆盖率的真实天花板：即便 code/data/postboot 全部做完，只要 RAM 和 settings 不动，总覆盖率也过不了 50%。优先把 `out/ram_accessor_map.tsv`、`out/ram_reads/*.bin` 的候选落成 `high`，并把 settings 的 41 个未定单元接进最终映射。
2. **解锁构建门禁：811 处裸字面量 + 2 个当前 `#error`**
   当前头文件只剩 `touch_scan`、`memmode_word` 两条未解析；`build/gx9-build.log` 是 22:39 的快照（20 行 error、4 个唯一消息、5 个编译单元级联），已包含随后解决的 `pget_mpl`/`quality_list`，但**字面量没清完前构建仍会被门禁拒绝**。需要：① 补上两条剩余映射；② 把 `check_literals.py` 的 811 处（640 地址）全部改写成 SDK 符号；③ 重跑构建确认 `nova_entry` 出现、产物生成。
3. **program_code 还差 113/261（56.7% 已完成），postboot 还差 45/73（38.4%）**
   这两块是执行路径/钩子落点，错一个就是真机变砖。优先 program_code（113 条，且包含 NOVA 的入口/蹦床），再收 postboot 的 45 条；data 只剩 16 条，可以顺带收尾。

---

## 6. 接入 `tests/run_checks.py`

只加了一行 CHECKS 条目（未改其它逻辑）：

```python
    ("gx9.verify", ["port/gx9/verify.py", "--no-suite", "--gbk"], "GX9 验收台：8 项指标 PASS/WARN/FAIL"),
```

- `--no-suite`：避免“套件调用 verify、verify 又跑套件”的递归；M8 在套件内显示为 SKIP。
- `--gbk`：`run_checks.py` 用 `subprocess.run(..., text=True)` 按系统代码页（cp936）解码子进程输出，verify 默认的 UTF-8 中文会让它的读取线程抛 `UnicodeDecodeError`；GBK 输出可被严格解码。
- 接入后套件共 7 项：6 项原有检查 PASS + `gx9.verify` FAIL（因为 M2/M4/M5 未过），套件退出码 1。这正是验收台作为门禁想要的效果。
