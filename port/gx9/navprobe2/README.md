# navprobe2 — GX9 菜单探针 v2（断电存活检测 + 修正写序 + MenuRefreshStates 复检）

> 产物：`out/GX9LDR_NAVPROBE2.BIN`（GXLD，14,704 B，入口 `0x00A13009`，Thumb）
> sha256：`55766240a23079fe0260d29df710a6ac3b6774cbfdf127adfd94d0f72c4a48bd`
> 构建：`sh port/gx9/navprobe2/build_navprobe2.sh`（全部离线）
> 解析：`python port/gx9/navprobe2/parse_dump.py NOVAHOLD.LOG`（已识别 v2 新行）
> 报告：`reports/navprobe2-2026-12-09.md`
> 证据：`port/gx9/navprobe2/out/build-info.txt`、`navprobe2.disasm.txt`、
> `navprobe2-unicorn.log`、`navprobe2-inject.log`、`navprobe2-recheck.log`

本目录是**纯新增**产物：从 `port/gx9/navprobe/` 复制后修改，**原 navprobe 一个字节都没动**
（构建脚本在出包前后各算一次 v1 目录的 sha256 并硬校验：`c791d2dc35aceac7…`）。

v1 的九块 dump、模板比对、G_BLOCK 扫描全部保留；v2 只改三件事：

1. **注入写序**：`sub` → `state/type` → `id`，每步独立 4 字节写 + `dcache_clean` 32 字节行，
   末尾 `dsb sy` + 再 clean 一次；
2. **MenuRefreshStates**：写完 500 ms（`dly_tsk`，不忙等）复检，`state` 或 `id` 被改回就重写，
   最多 2 次；判定“注入是否生效”的签名**排除 row state 字节（+2）**；`REVERT=1` 的归属判定
   同样排除 +2，恢复按安全反序（先 id/state/type、后 sub）；
3. **断电存活检测**：在任何安装动作之前读四个站点，判定 `0 = ORIG / 1 = 我们的补丁字 /
   2 = 其它`。任一站点不干净时 `INJECT=1` 直接 `refuse=0x47`，一个字节都不写。

---

## 1. 目录里有什么

```
port/gx9/navprobe2/
  navprobe2.c            载荷本体（presit + dump + 扫描 + v2 注入/复检/恢复）
  probe.h                全部地址/常量/规则，带出处（v2 新增 PRE_* / MRS_* / P15_* / INJ_*）
  probe_plat.c           只读平台层（唯一写助手 probe_store32）
  plat_gx9.h             与 v1 逐字节相同的平台头
  navprobe2.ld           ENTRY(entry) + INCLUDE ../nova_payload_gx9.ld
  build_navprobe2.sh     一条命令构建 + 全部门禁
  check_navprobe2.py     静态契约（90 条断言）
  test_navprobe2_unicorn.py  真二进制 + 真固件字节 + 真机 RAM dump（100 条断言）
  parse_dump.py          日志解析器（v2 感知：presit / inject_seq / inject_recheck / inject_final）
  card/GX9卡-探针v2-安全/   INJECT=0，窄扫描 0x06130000..0x06140000
  card/GX9卡-探针v2-注入/   INJECT=1 REVERT=0，同窄扫描
  out/                   构建产物与证据
```

---

## 2. 断电存活检测（`presit`）——本次飞行最关键的数据

上游 NOVA `unhook.h` 写明“**电源开关不清 RAM，旧补丁会活过断电**”。若 GX9 同样如此，则我们
所有“断电即恢复”的假设都要改。v2 在 **settle 之前、任何安装动作之前**读这四个站点：

| 站点 | 名字 | 已知原值（内存字节序） | 我们载荷会写的补丁字 |
|---|---|---|---|
| `0x0480A442` | swap funnel | `40 4a 70 b5` (`B5704A40`) | `94 f6 29 9e` (`9E29F694` = B.W → `0x03E9F098`) |
| `0x041B4EE4` | publisher | `30 b5 85 b0` (`B085B530`) | `01 20 70 47` (`47702001` = `movs r0,#1; bx lr`) |
| `0x0407F9AA` | applier | `10 b5 ce b0` (`B0CEB510`) | `1f f6 8d bb` (`BB8DF61F` = B.W → `0x03E9F0C8`) |
| `0x041B5C2C` | key pack | `ff f7 90 fa` (`FA90F7FF`, `bl 0x041B5150`) | `e9 f4 5a ba` (`BA5AF4E9` = B.W → `0x03E9F0E4`) |

来源：三个 program 地址读 `out/gx9_dec/03_program.bin`（基址 `0x03E80000`），funnel 读
`out/gx9_dec/05_postboot1.bin`（基址 `0x047F0000`，偏移 `0x1A442`）；funnel 也与
`port/gx9/novahold/sites.h` 的 `FUNNEL_ORIG` 一致。

日志（**内存顺序**，相机里怎么存就怎么打）：

```
[probe] presit=0480A442:404A70B5,041B4EE4:30B585B0,0407F9AA:10B5CEB0,041B5C2C:FFF790FA
[probe] presitcode=0480A442:0,041B4EE4:0,0407F9AA:0,041B5C2C:0
[probe] presite site=0480A442 name=swap_funnel val=404A70B5 code=0 why=orig
[probe] presite site=041B4EE4 name=publisher   val=30B585B0 code=0 why=orig
[probe] presite site=0407F9AA name=applier     val=10B5CEB0 code=0 why=orig
[probe] presite site=041B5C2C name=key_pack    val=FFF790FA code=0 why=orig
[probe] presit_clean=1 prev=0
```

判定码：`0` = 等于已知原值（干净）；`1` = 等于我们某个载荷会写的补丁字（**上一次的补丁活过来了**）；
`2` = 其它（固件版本不同，或别人的补丁）。

**只要任一码非 0，注入档就拒绝安装**（`[inject] refuse=0x47 reason=persistence_site_not_clean`，
零写）。这不是保守，而是 fail-closed：在不知道相机处于什么状态时叠加写入没有意义。

---

## 3. 注入 v2：写序、复检、恢复

`INJECT=1`（默认 0）把一行 `{u16 id, u8 state, u8 type, u32 sub}` 写进 `0x05EB9660`（页 0x15
第一个空槽）。`sub` 从页 0 第 9 行 `0x05EB0928+4` 复制，绝不发明地址。

### 3.1 写序

```
1. store32(+4, sub)                    id 仍是 0，行“未被认领”
   dcache_clean(0x05EB9660, 32)
2. store32(+0, {id=0, state=4, type=1})
   dcache_clean(0x05EB9660, 32)
3. store32(+0, {id=0x19, state=4, type=1})
   dcache_clean(0x05EB9660, 32)
4. dsb sy
5. dcache_clean(0x05EB9660, 32)        再一次
```

每一步都是**对齐的 32 位独立写**，不会出现“id 有效但 sub 是垃圾”的中间态。载荷自己把这三步
记成审计行（`inject_wseq=`），离线 unicorn 再用写钩子独立审计（N3.1/N3.2）：

```
[inject] inject_seq=sub,statetype,id
[inject] inject_wseq=+04:05EB5240,+00:01040000,+00:01040019
```

### 3.2 延迟复检与重写

上游 `natmenu.h`：`MenuRefreshStates 0x2152CC` 每次打开菜单都会重写 row state 字节（`+2`）。
v2 在写完后 `dly_tsk(500)` 再读 8 字节：

* 若 `state` 或 `id`（或 type/sub）被改回 → 用同样写序重写，**最多 2 次**；
* 每次重写都记 `[inject] rewrite=N why=diff:0x…`；
* 最终记 `[inject] inject_recheck=N`（复检次数）与 `[inject] inject_final=<8 字节> sig_ok=… state_ok=… id_ok=…`；
* **`sig`（是否生效）排除 state 字节**：相机允许拥有 +2；`state_ok` 单独报告。

相机改 state 一次时的日志（`out/navprobe2-recheck.log`）：

```
[inject] recheck round=1 diff=0x00000004 sig=1 state_ok=0 bytes=19 00 00 01 40 52 EB 05
[inject] rewrite=1 why=diff:0x00000004 bytes=19 00 00 01 40 52 EB 05
[inject] recheck round=2 diff=0x00000000 sig=1 state_ok=1 bytes=19 00 04 01 40 52 EB 05
[inject] inject_recheck=2 inject_rewrite=1
[inject] inject_final=19 00 04 01 40 52 EB 05 sig_ok=1 state_ok=1 id_ok=1
```

相机每次都把 state 改回 0 时：`inject_recheck=3`、`inject_rewrite=2`、`sig_ok=1 state_ok=0`，
然后停止（有界，不无限重试）。

### 3.3 恢复（`REVERT=1`，默认）

所有退出路径（DUMPMENU=0 的 skip、无样本、正常结束）都会调用 `inject_revert()`。恢复用**安全反序**：

```
1. store32(+0, 原 id/state/type)    id 先回到 0 → 行不再被认领
   dcache_clean(..., 32)
2. store32(+4, 原 sub)
   dcache_clean(..., 32)
3. dsb sy + 再 clean
```

归属判定同样**排除 state 字节**：即使相机把 +2 改回 0，只要 id/type/sub 还是我们的，就仍然恢复
（不会因为 state 被改而拒绝恢复自己的行）。恢复读回不一致时**最多再试 1 次**（同样有界）。
绝不覆盖“已经不是我们的”行：此时记 `revert=refused`。

### 3.4 写前四道闸

| 闸 | 条件 | 拒绝码 |
|---|---|---|
| 0 | 四个 presit 站点必须全部 `code=0` | `0x47` |
| 1 | 槽的前 8 字节必须全零 | `0x41` |
| 2 | 复制的 `sub` 必须落在 `[0x05EB0000, +0x28D7C)` | `0x42` |
| 3 | 前 8 字节必须仍等于闸 1 读到的值 | `0x43` |

任一不过：**零写**，只记 `[inject] refuse=0xNN reason=…`。

---

## 4. 另外两条只读

* `0x0413E53A`（GX9 的 `MenuRefreshStates` 服务入口）：读 4 字节并与镜像常量
  `70 b5 f2 f7` 比对，记 `[probe] mrs=0413E53A:70B5F2F7 orig=70B5F2F7 ok=1`；不一致只记
  `ok=0`，不阻断飞行。
* 页 0x15（`0x05EB9660`）前后各 `0x40` 字节：注入前 dump 为 `p15_pre` / `p15_aft`，注入后
  再 dump 为 `p15_pre_post` / `p15_aft_post`，便于直接对比行状态；两个窗口都不含行本身，
  所以注入前后应当逐字节相同（测试 N3.7）。

---

## 5. 日志新增行（其余与 v1 相同）

```
[probe] presit=<addr>:<8 hex>,...          四个站点，内存顺序
[probe] presitcode=<addr>:<0|1|2>,...
[probe] presite site=<addr> name=<name> val=<8 hex> code=<n> why=<orig|patch_alive|other>
[probe] presit_clean=<0|1> prev=<0|1>
[probe] mrs=0413E53A:<8 hex> orig=70B5F2F7 ok=<0|1>
[probe] block=05EB9620 len=00000040 name=p15_pre
[probe] block=05EB9760 len=00000040 name=p15_aft
[inject] inject_seq=sub,statetype,id
[inject] inject_wseq=+04:<val>,+00:<val>,+00:<val>
[inject] wrote=<8 B> readback=<8 B> match=<0|1> state_ok=<0|1>
[inject] recheck round=<n> diff=0x<8 hex> sig=<0|1> state_ok=<0|1> bytes=<8 B>
[inject] rewrite=<n> why=diff:0x<8 hex> bytes=<8 B>
[inject] inject_recheck=<n> inject_rewrite=<n>
[inject] inject_final=<8 B> sig_ok=<0|1> state_ok=<0|1> id_ok=<0|1>
[inject] revert=<ok|fail|skipped|refused> retry=<0|1> readback=<8 B>
[probe] presit_codes=<c0><c1><c2><c3> presit_clean=<0|1> mrs_ok=<0|1>
```

`presit` 是**第一条**落盘的业务数据（在 settle 和 6 MiB 扫描之前 flush），所以即使扫描中途
data abort，卡上也已经有它。

---

## 6. 安全边界

* **INJECT=0**：`inject_apply()` 第一句 `if (!cfg.inject) return;`，且它唯一的调用点在
  `entry` 的 `if (cfg.inject)` 里；`probe_store32` 只被 `inj_write_row`（3 次）和
  `inj_restore_row`（2 次）调用，`inj_write_row` 只被 `inject_apply` 调用，`inj_restore_row`
  只被 `inject_revert` 调用（静态检查 B4–B7 钉死）。unicorn 写钩子罩住
  `0x03E00000..0x0A000000`：INJECT=0 全程 **0 写**（N1.3）。
* **不接管屏幕**：`0x03E9F098`（near stub 槽）与 `0x03E9F0C8`（OSDOFF 跳板）两个常量**不在
  镜像里**；`0x0480A442` 只被读 4 字节（presit），没有任何分支/调用指向它（N1.5、C3/C4）。
* **fail-closed**：每个循环有界；每个失败都是一行日志然后走恢复/返回路径；presit 不干净时
  注入直接拒绝。
* **唯一真实风险**：6 MiB 扫描碰到未映射页会 data abort → 相机重启（无写、无损坏）。两张卡
  都已把扫描收窄到 `0x06130000..0x06140000`（有真机读回证据的窗口）。

---

## 7. 测试（全部离线）

| 套件 | 条数 | 跑什么 |
|---|---|---|
| `check_navprobe2.py` | **90** | 布局；唯一写助手与它的 5 个调用点/2 个调用者；`inject_apply` 早退；写序函数结构（3 store + 4 clean + dsb）；复检 500 ms；presit 站点/常量；禁用符号；stub 常量缺席；日志 token；8.3；栈 |
| `test_navprobe2_unicorn.py` | **100** | 真二进制 + 真固件字节 + 真机 RAM dump：INJECT=0 零写、presit 三码、写序审计、复检重写（state/id/sub）、有界重试、恢复、三道旧闸、预算/窄扫描、确定性、两张卡 CFG |
| 合计 | **190** | 0 failed |

```sh
sh port/gx9/navprobe2/build_navprobe2.sh
```

构建脚本还会：两次独立链接逐字节相同；9 个已发布 BIN 的 sha256 前后一致；`repo/` 快照一致；
v1 `port/gx9/navprobe/` 目录 sha256 前后一致。

---

## 8. 两张桌面卡

| 卡 | CFG | 用途 |
|---|---|---|
| `GX9卡-探针v2-安全` | `INJECT=0 REVERT=1`，窄扫描 `0x06130000..0x06140000` | **先跑这张**：拿 presit 判定 + 菜单块基线 |
| `GX9卡-探针v2-注入` | `INJECT=1 REVERT=0`，同窄扫描 | 只有 presit 全 0 才跑；写一行 My Menu，留到关机 |

两张卡的 `NOVAHOLD.CFG` 都过 `python port/gx9/check_card_cfg.py`（PASS）。卡根：
`a:\GX9LDR.BIN`（= 本目录产物）+ `a:\NOVAHOLD.CFG` + `a:\NOVALANG.BIN`。

**顺序不能反**：安全档是注入档的前提；注入档本身也会再查一遍 presit，不干净就拒绝。

---

## 9. 一句话操作

```
安全档：插卡 → 开机 → 等相机起来（约 5–6 秒）→ 关机 → 取卡 → parse_dump.py NOVAHOLD.LOG
看      [probe] presitcode=… 是否全 0；不是 0 就停，别飞注入档。
注入档：确认全 0 后换卡 → 开机 → 进 MENU → My Menu 看有没有 "Dynamic" → 关机 → 取日志。
```
