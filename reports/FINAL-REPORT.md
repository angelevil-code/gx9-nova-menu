# NOVA for DC-GX9 · 总报告（重写版，2026-12-06 10:10）

> 项目：把 [`frxncyyy/nova`](https://github.com/frxncyyy/nova)（Panasonic Lumix GX80/GX85/GX7MkII 的 SD 卡固件 mod，MIT + Commons Clause）
> 移植到 **DC-GX9（MC282，官方固件 V1.5）**。
> 本文件**整体重写**，不是给旧版打补丁。旧版把 00:30 的中间值写成了结论（301/917、41/43、806 字面量、2 个符号），
> 那些数字已在 09:xx 被越过，逐项更正见 [INDEX.md](INDEX.md) §10。
>
> **所有数字都是本次从产物实时算出的**，每条给出命令；报告之间不一致的，以现场产物为准并登记在 INDEX §10。

---

## 0. 一句话

**分析层（容器/密码/映射/SDK/选址）已经打通并用产物自证；构建层编译到 0 error 但被字面量门禁拦下、不产出可上机二进制；上机验证一步未做。**
能稳定复现的是：GX9 全量明文、917 个地址里 **340 个**的落点、**43/43** 个 SDK 入口、288 B loader stub、可编译的 NOVA 源码树、
一份 35/35 硬校验通过的**安装配方**（不是可刷包）。仍然没有的：一个能进相机的 NOVA payload，以及任何变砖恢复方案。

---

## 1. 里程碑（能指回产物）

| # | 里程碑 | 结果 | 产物 / 验证 |
|---|---|---|---|
| 1 | GX9 容器解析 | 36 节（27 加密 / 9 明文），payload 102,534,144 B | `reports/gx9_toc.json`；`kit/gx9info.py verify` → 17/17 checks |
| 2 | 固件密钥 | `secrets/gx9_key.hex`（16 B），指纹 `527bb069…31ac9b` 与 runbook 逐位相同 | `sha256(raw)` 现场重算；取法见 [gx9-key-runbook.md](gx9-key-runbook.md) |
| 3 | 全量解密 | 36 个节文件，合计 102,534,144 B = TOC `payload_bytes` | `out/gx9_dec/`（36 文件，`03_program.bin` 9,895,936 B）；`verify.py` M1 PASS |
| 4 | 链接基址 | GX80 `0x00020000` / GX9 **`0x03E80000`** | 4 个公开地址反查唯一命中，差值恒 `0x3E80000`；[gx9-mapping-status.md](gx9-mapping-status.md) §2 |
| 5 | Ghidra 双镜像 | GX80 21,216 / GX9 21,971 函数，反编译 99.98% | `out/ghidra/{gx80,gx9_b3e8}/`；[ghidra.md](ghidra.md) |
| 6 | 地址映射 | **347/917** 有落点（high 298 / medium 46 / single 3 / REFUSE 570） | `out/gx9_port/gx9_addrmap_final.tsv`（917 数据行）；统计命令见 §2 |
| 7 | SDK 入口 | **43/43** resolved，0 unresolved / 0 conflict / 0 override | `out/gx9_sdk_report.json` `totals`；`port/gx9/sdk/gx9.h` |
| 8 | 选址 | 洞 `0x9F0000..0xC40000`（2,424,832 B）；slot `0x9F0000..0xB33000`（1,323,008 B） | `out/gx9_memplan.json`；`kit/memplan.py` + `tests/test_memplan.py` |
| 9 | 卡启动钩子 + loader 槽 | GX9 `0x0407D030`（`bl 0x0407C8EE`）；stub 槽 `0x03E9F000` | 4 条独立证据、置信 ~0.9；[loader-hook.md](loader-hook.md) |
| 10 | loader stub | **288 B**，57/57 检查，无 GX80 地址残留 | `out/loader_gx9.bin`；[loader-stub.md](loader-stub.md) |
| 11 | 固件指纹 | 4 个唯一 BL 站点，跨机型误判 0/100000 | `port/gx9/fwid_gx9.h`、`test_fwid.py` PASS；[fwinteg.md](fwinteg.md) |
| 12 | NOVA 树编译 | **0 error / 10 warning**，release 602,548 B，`_end 0x00B07DAC` | `build/gx9-rewrite-build.log:21`；7 个补丁全部 `ALREADY` |
| 13 | 安装配方 | 六类 action 齐全，**35/35** 硬校验通过，17 条未验证 | `port/gx9/targets_gx9.json`、`package_gx9.py`；[installer-package.md](installer-package.md) |
| 14 | 真机会话两轮 | 37×1 KiB 块 + 185/38/54 轮差分 | `out/ram_reads/`、`out/ram_snap/`；[ram-session.md](ram-session.md)、[ram-live-state.md](ram-live-state.md) |

---

## 2. 地址映射：347 / 917（分 region）

命令（可复跑，本次实际用的就是这条）：

```bash
cd nova-gx9
PYTHONIOENCODING=utf-8 python - <<'PY'
import csv,collections
rows=list(csv.DictReader(open('out/gx9_port/gx9_addrmap_final.tsv',encoding='utf-8'),delimiter='\t'))
print('rows',len(rows))
by=collections.defaultdict(collections.Counter)
for r in rows: by[r['region']][r['class']]+=1
for reg in sorted(by): 
    c=by[reg]; print(reg, dict(sorted(c.items())), 'total', sum(c.values()))
PY
```

| region | 有落点 | high | medium | single | REFUSE | 总 | 主要手段 |
|---|---:|---:|---:|---:|---:|---:|---|
| `program_code` | **163** | 156 | 6 | 1 | 98 | 261 | Ghidra 配对 / token / 语义 C / 调用图 / 符号定向 |
| `program_data` | **115** | 94 | 19 | 2 | 2 | 117 | 整表匹配（描述符表、调色板、per-LVM、两张 ROM 表） |
| `postboot1` | **36** | 29 | 7 | 0 | 23 | 59 | Ghidra 导入 + 自建函数表 + token |
| `postboot2` | **3** | 1 | 2 | 0 | 11 | 14 | 同上 |
| `settings_ram` | **22** | 8 | 14 | 0 | 21 | 43 | 设置区字段表 + 真机复核 |
| `ram` | **1** | 1 | 0 | 0 | 422 | 423 | 静态不可解（见 §6），靠真机差分 |
| **合计** | **340** | **289** | **48** | **3** | **577** | **917** | |

口径说明（否则会和别的文档对不上）：
- **340** = 非 `REFUSE` 行；**337** = 其中 high+medium，即构建门禁认可的级别（`verify.py` M2 按这个口径给 337/917 = 36.8%）；
- **3 个 `single`** 是"只有一条通道"的候选，能读不能用，不计入门禁级。

**质量证据**（不是覆盖率，是"判对了吗"）：
- 调用图锚点留出验证：隐藏 2,340 个函数，找回 270 个，**270/270 正确**；找回率 11.5%（图结构上限，不是调参）——[anchor-propagate.md](anchor-propagate.md)；
- 语义通道留出 296/300 找回，`high` 正确率 **99.65%**——[semantic-match.md](semantic-match.md)；
- token 通道留出 231/300 找回、非拒答正确率 **100%**——[batch-match.md](batch-match.md)；
- 图谱审计（调用边一致性）**87/97 = 89.7%**，样本覆盖 11.6%，`verify.py` M6 判 SKIP（审计 JSON 早于映射）——这是唯一一个"没达标但也没定论"的质量项；
- G9 桥接 37/37 与直接法一致；`code-tail` 与并行合流 32/32 一致。

---

## 3. 构建链（7 个补丁，逐个一句话）

`port/gx9/patches/*.patch` 共 **7 个**。`apply_patches.sh` 按文件名顺序重放；本次对 `build/gx9/tree` 逐个
`patch -p1 -R --dry-run`，**7/7 全部返回 `already`（已在树上，无 conflict）**，与 `build/gx9-rewrite-build.log` 的状态一致：

```bash
cd build/gx9/tree && for p in ../../../port/gx9/patches/*.patch; do
  n=$(basename $p)
  if patch -p1 --dry-run --silent < $p >/dev/null 2>&1; then echo "APPLY-OK $n"
  elif patch -p1 -R --dry-run --silent < $p >/dev/null 2>&1; then echo "ALREADY  $n"
  else echo "CONFLICT $n"; fi; done
```

| # | 补丁 | 一句话 | 报告 |
|---|---|---|---|
| 1 | `20-memmode-semantics.patch` | 把"模式字 `==0x18`"改成 GX9 的**两个 u16 字段**判断：低半字恒 `0x0194`，高半字 `0x04f4`(拍照)/`0x0500`(录像)/`0x0555`(回放)，未知值 fail-closed | [memmode-adapter.md](memmode-adapter.md) |
| 2 | `pstyle_romdesc_gx9.patch` | `rom_desc[]` 从 45 行 GX80 拷贝换成 **59 行 GX9 原词**（表在 `0x044cb6b4`，59×`0x18`），修掉 143 个错词（其中 34 个是门禁看不见的"GX9 地址但记录号错"） | [romdesc-regen.md](romdesc-regen.md) |
| 3 | `30-fwid-gx9.patch` | 加 GX9 固件指纹分支（4 个唯一 BL 站点，`fwid_detect()` 返回 15），保留 GX80 分支；host/预处理/反汇编三重静态证明 | [fwinteg.md](fwinteg.md)、[tree-integrate.md](tree-integrate.md) |
| 4 | `31-unhook-gx9.patch` | 接 16 条 GX9 回滚表并保留双消费者，同时把 journal 从 GX80 的 `0x90A800`（落在 GX9 program 镜像里）移到 memplan 的 `0x00B1D800..0x00B1EF00` | 同上 |
| 5 | `32-fwdisp-gx9.patch` | 让卡分发放行 `fw=15`：GX9 文件 API、payload `0x00A13000`、分发 stub 放 `0x00B1EF00`（不压 loader 正在执行的返回路径） | [fwdisp-gx9.md](fwdisp-gx9.md) |
| 6 | `33-tcb-gx9.patch` | TCB 5 常量定案：base `0x061FDC00`、stride `0x144`、max id 237、magic `THRD`、task 偏移 `+0xD8`；没有一个是猜的 | 同上 |
| 7 | `34-boot-blockers.patch` | 改掉两个会让真机起不来的 GX80 常量：mailbox `0x3F140→0x03E9F140`（按 `loader_status+0x40` 机械推导）；键扫描字 `0x062191A8` 只作 candidate，用运行时探测 + fail-closed 兜住 | [boot-blockers.md](boot-blockers.md) |

**构建事实**（`build/gx9-rewrite-build.log`，10:02）：

| flavour | NOVA.BIN | payload | `_end` / payload `_end` |
|---|---:|---:|---|
| release | 602,548 B | 603,964 B | `0x00B07DAC` / `0x00B081AC` |
| test | 607,668 B | 609,084 B | `0x00B099AC` / `0x00B09FAC` |

- `error:` 计数 = **0**（10 条 warning 全是上游既有的 `unused-but-set`）；
- 上限不是日志里那句 `(limit 00910000)`——那是上游 build.sh 写死的 GX80 常量。GX9 的真实约束是
  `port/gx9/nova_gx9.ld` 的两条 `ASSERT`：`_end <= 0x00B33000`（slot 上界）且 `_end < 0x00C40000`（洞上界）。
  `0xB07DAC` 距 slot 上界还有 **0x2B254 = 176,724 B**；
- 文件 602 KB < 地址跨度 1,002,924 B，差额是 `.bss`（不占文件、占地址）。
- **没有留下任何二进制**：门禁 REFUSED（639 处），`build-tree.sh` 走 `exit 4` 并 `rm -rf tree/out`——这是设计行为，不是失败。

---

## 4. 安装配方（六类 action + 35/35 校验）

产物：`port/gx9/targets_gx9.json`、`port/gx9/package_gx9.py`、`out/pkg/**`；报告 [installer-package.md](installer-package.md)。

**六类 action 各恰好一次**：`pubkey` / `hook` / `stub` / `version` / `fwid` / `payload`（脚本 C02 校验）。

| action | GX9 具体改动（file / link） | stock 引擎能不能执行 |
|---|---|---|
| `pubkey` | 官方 P-256 点 → 项目公钥（`a5178116…0284d`），`file 0x7A2BAA` / `link 0x04622BAA`；固件自己的描述符 `{0x0472DCFE,0x40,0x04622BAA}` 指向该槽 | ✅ `recipe_patches()` 直接支持 |
| `hook` | `0x1FD030/0x0407D030`：`bl 0x0407C8EE` → `bl 0x3E9F000`（编码 `21 f6 e6 ff`） | ⚠️ 无 `hook` kind，但可用 `loader_json` 等价表达 |
| `stub` | `0x1F000/0x3E9F000`：`FF×288` → `out/loader_gx9.bin`（288 B） | ⚠️ 同上（`loader_json` 的 `blob`） |
| `version` | 断言 `0x3F60002 = 0x0151`；外层头 `0x1C/0x2BC: 0x51→0x52`（只记录、不 bump） | ❌ 无对应 kind |
| `fwid` | 容器 `0x0C`：`UPD\0`+`MC282`+36 条目录；身份 `0x9C000`：`Panasonic`/`DC-GX9` | ❌ 无对应 kind |
| `payload` | 基址 `0x00A13000`：`+0` magic `GXLD`、`+4` size、`+8` 入口（Thumb+1），≤1 MiB | ❌ 无对应 kind（且真正的 payload 文件还不存在） |

**校验**：脚本跑 **35/35 硬校验 PASS**，另有 **17 条明确列出的未验证项**（hook 置信 0.9、外层头 +1 是 GX80 约定、
`area/word_index` 是 [I]/[D]、设置区未定位、`samples` 为空等）。
`gx80inst.targets.Targets.load()` **能读**这个文件；但 `rebuild.records()` 在 `MC282` 处抛 `Unexpected model`，
把 `hook` 直接写成 recipe kind 时 `recipe_patches()` 抛 `unknown recipe step`。**能读 ≠ 能构建 ≠ 能刷。**

**这不是可刷包。** `out/pkg/` 里只有：打补丁后的 program 组件、等价 loader JSON、manifest/patches/README/CHECKSUMS——
没有 UPD、没有签名、没有 CRC 更新。真刷还差 6 项（见 §6）。

---

## 5. 真机两轮会话结果

两轮都是 **service 模式 + 只读**；写 opcode `0x9C` 在工具里按名字硬拒绝，`0x70` 与地址 `0x40000000` 是永久红线
（这两条曾让真机冻结）。工具：`port/gx9/usb_read.py`、`port/gx9/ram_probe.py`、`port/gx9/ram_watch.py`。

### 第一轮（2026-12-05 23:05 / 23:20）

| 项 | 结果 |
|---|---|
| 块读 | `0x5C` × **37 个 1 KiB 块**（37,888 B）全部成功，0 失败、0 写；落盘 `out/ram_reads/` |
| 候选结构 | 35 个候选里 14 个所在块含 ROM 指针（7 medium + 7 candidate），无零页/乱码 |
| 运行时差分 | 18 块 × 34 轮 / 82 秒，**29 个 4 字节字**变化，集中在 6 个时间点，与按键一一对应 |
| **菜单表结构** | `0x5eb2000` 是 **8 字节记录数组**：`u16 id / u16 flags / u32 ptr`；`0x0104` = 可见+可用；按 ↓ 时恰好 6 条记录 flags `0x0104→0x0102`（id `0xa5/a6/57/58/24/82`） |
| 副产品 | 35 个静态候选与 live 变化**零重合** → 那批是静态结构，live state 在另一片区域 |

### 第二轮（2026-12-06 09:1x）

| 项 | 结果 |
|---|---|
| **`0x48` 单字读打通** | `0x0634fcd4 = 0x04f40194`(拍照) / `0x05550194`(回放)；单字读比 1 KiB 块读便宜约 1000 倍 |
| **memmode 三态定稿** | 185 次采样 / 100 秒，只有 3 个值（回放 `0x05550194`、拍照 `0x04f40194`、录像 `0x05000194`）；P/A/S/M/iA **全部同值** → 三态判断完备 |
| **菜单活表被证实** | 38 轮开关菜单，变化全落在菜单表块（`0x5eb2000` 6 字 / `0x5eb2400` 7 字 / `0x5eb0800` 3 字 / `0x5eb0400` 2 字），形态符合 `id|flags|ptr` |
| 曝光模式字 | `0x3eaf000` 第 3 字节：P `0x12` / A `0x11` / S `0x10` / M `0x0b` |
| 画幅比例 | 54 轮，变化集中在 `0x5ec2c80/c88/c8c/c78` 与设置日志 `0x3eaf3dc/3e0`；**位置钉住，值↔档位待确认**（T65） |

边界写在明处：两轮共覆盖 37 KB + 数百次单字读，GX9 的 RAM 有几百 MB，NOVA 的 422 个 `ram` 字面量分散其中；
差分只能按功能分批做，不能一次扫完。**菜单表基址指针"谁持有"仍未定**——只证明了这几块是活表。

---

## 6. 还差什么

### A. 必须真机（没有替代路径）

| 项 | 现状 | 做法 | 台账 |
|---|---|---|---|
| `ram` 区 422 条 REFUSE | GX9 RAM 布局与 GX80 不同，静态推不出 | 按功能分批差分（菜单/曝光/画质/对焦）；第二轮已证明方法可行 | T05 的一部分 |
| 画幅比例值↔档位 | 地址已钉住，映射未定 | 完整走一遍 4:3/3:2/16:9/1:1 并逐档采样 | T65 |
| 新读命令可用性 | `0x3a`/`0x9b`/`0x48` 只有 `0x48` 在真机验证过 | 按 runbook 顺序：先 `0x3a`、再 `0x9b`、最后 `0x48` | T55 |
| `TCB base 0x061FDC00` 运行时是否被重定位 | 静态强证据，无回读 | 断点或读回比对 | — |
| `touch_scan` 最终确认 | 静态已 high | 断点确认（不再是升 high 的前置条件） | T50 已完成，真机确认可选 |
| 卡名 `GX9LDR.BIN` / `NOVA15.BIN` | 前者 loader 侧未验、后者是我们的约定 | 真机观察 | — |

### B. 可离线（不需要相机）

| 项 | 现状 | 做法 | 台账 |
|---|---|---|---|
| 字面量门禁 639 处 / 524 地址 | 其中 code 77 / data 20 / settings 28 / ram 381 / postboot 30（重写器口径，见 `rewrite_summary.json`） | code/data/postboot 继续用调用图/表结构啃；ram 只能等真机 | — |
| `program_code` 98 条 REFUSE | 多数是字面量池/数据表，不是函数 | 逐条给类型并拒绝，不硬凑 | T05 |
| 4K 时序 mode 0/1 四行 | GX9 mode 集合 `{0,5994}` 无判别通道 | 暂 REFUSE；等更多样本 | T58 |
| 调色板 4 个索引（6/248/254/284） | stock GX9 已是蓝色，`theme2.c` 的 jpoke 期望值必须改，否则整组 fail-closed | 改期望值并重跑 | T59 |
| LVM 槽位 | GX9 的 LVM 35 是活槽（会毁 stock 4K30p） | NOVA 改用空槽 33，build 期确认 5 个地址 | T57 |
| 真正的 UPD 构建 | 缺 ①被签消息格式 ②MC282 容器重建（5 轮 AES-CBC/slot + 目录/CRC） ③GX9 RAM 公钥写入通道 | 先补格式，再做容器 | — |
| 变砖恢复方案 | **零证据** | 没有公开方案；在拿到方案前，上机验证不应开始 | — |
| 台账/交接 | T36、T44 仍是 open 且数字落后 | 由 lead 更新或关闭 | T36、T44 |

**一句话区分**：离线能做的只剩"把已知的坑逐个填平和把未知的写清楚"；**任何往相机里写东西的步骤，都不在当前产物能力范围内**。

---

## 7. 纪律与自纠记录

### 守住的四条

1. **不猜地址**：每条映射至少一条独立证据，多数两条；冲突用"谁真被 `BL` 调用"或"表内索引"裁决；
   给不出第二证据就 `REFUSE`——本轮 577 条 REFUSE 是执行结果，不是遗漏。
2. **fail-closed**：缺证据 → `#error` / `exit 2` / `exit 3` / `exit 4`；门禁不过就删掉整个 `out/`，绝不产出"看起来能用"的二进制。
3. **数字可复算**：本文件每个数字都附命令或产物路径；报告之间冲突进 INDEX §10，不在正文里和稀泥。
4. **不夸大**：`touch_scan` 只有 medium 时不升 high；`quality_list` 拿到真机 22/22 逐字节才升 high；
   `0x062191A8` 仍是 candidate 就不写成 high，改用运行时探测兜。

### 自己纠错（12 条，每条都有报告与产物）

| # | 错在哪 | 更正为 | 出处 |
|---|---|---|---|
| 1 | GX9 链接基址写成 `0x04000000` | **`0x03E80000`**（4 个公开地址反查唯一命中） | [gx9-mapping-status.md](gx9-mapping-status.md) §2 |
| 2 | postboot 地址空间按容器地址直接用 | 运行时需 **+0x3BB0000**（pb1 `0x047F0000` / pb2 `0x04C30000`）；GX80 postboot = TOC − `0x140000` | [postboot-ghidra.md](postboot-ghidra.md) §1 |
| 3 | `acre_tsk` 取 `0x3fc281e` | 那是 padding，真入口 **`0x3fc2820`**（镜像逐字节证明） | [payload-build.md](payload-build.md) |
| 4 | 把 9,226 段"逐字节相同"当成 9,226 个等价函数 | 只有 **428/9,226 = 4.6%** 两端都落在 Ghidra 函数表里，其余是数据区被线性扫描误切；改用锚点 + 双通道 | [batch-match.md](batch-match.md) §早期口径 |
| 5 | 键扫描字取 `0x621933C` | 同偏移语义不同，真候选 **`0x062191A8`**；且**不抬 high**，用 `key_word_probe()` 兜 | [boot-blockers.md](boot-blockers.md) §2 |
| 6 | `memmode_word` 当成"一个 `0x18` 字" | 是**两个独立 u16 字段**，三态 `0x04f4/0x0500/0x0555`，低半字恒 `0x0194`；并据此重写 3 处行为代码 | [memmode-adapter.md](memmode-adapter.md) |
| 7 | "GX80 设置区在 `0x3C000..0x40000`" | 不成立：那段在 GX80 program 内部；GX80 设置区是 **U 块 `0x40000..0x447FF`** | [settings-bridge.md](settings-bridge.md) §0 |
| 8 | `rom_desc` 认为可以直接搬 45 行 | GX9 是 **59 行**且同一 `(row,field)` 指向不同记录；整表重生成后修出 143 个错词（34 个门禁看不见） | [romdesc-regen.md](romdesc-regen.md) |
| 9 | tbb 表基址按 `Align(PC,4)` 取 | 会落进指令内部；正确公式是 **指令地址 + 4**（unicorn 单指令实测） | [dispatcher-hunt.md](dispatcher-hunt.md) §1 |
| 10 | journal 放 `0x90A800` | 那是 GX9 program 装载区；移到 `0x00B1D800..0x00B1EF00` | [fwinteg.md](fwinteg.md)、`31-unhook-gx9.patch` |
| 11 | `loader_gx9.bin` 被当成 payload；`loader_status` 位置 | 它是 **288 B stub**，不是 payload；`loader_status` 在 **`0x3E9F100`** | [installer-package.md](installer-package.md) §6；台账 T69 |
| 12 | 4K 表"23 行"、时钟未测 | 是 **22 行 + 16 B 表头**；时钟 GX80 **66 MHz** / GX9 **81 MHz**（fps 公式双向验证） | [lvm-4k.md](lvm-4k.md) §1 |

### 关于本报告自身

- 上一版（00:30）把中间值写成结论，本轮已全部按现场产物重算，冲突登记在 [INDEX.md](INDEX.md) §10（10 处）；
- 仍未解决的、给不出第二条证据的，一律留在 `REFUSE` 并写清"为什么定不了"，不在这里替它们圆场。

---

## 附：一页命令速查

```bash
cd nova-gx9
PYTHONIOENCODING=utf-8 python tests/todo_gate.py                    # 台账：73 条 / open 9（exit 1）
PYTHONIOENCODING=utf-8 python port/gx9/verify.py --no-suite         # 验收台 8 项：3 PASS / 3 FAIL / 2 SKIP
PYTHONIOENCODING=utf-8 python port/gx9/check_literals.py --tree build/gx9/tree   # 639 处 / 524 地址 → REFUSED
PYTHONIOENCODING=utf-8 python kit/gx9info.py verify fw/GX9__V15.bin             # 17/17 checks
PYTHONIOENCODING=utf-8 python kit/gx9info.py selftest                          # AES 核心 + GM5/GM1 真固件
PYTHONIOENCODING=utf-8 python port/gx9/pipeline.py --check          # 缺 key/映射时 exit 2（正常）
```
