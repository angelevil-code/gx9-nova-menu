# navsub — 只做一件事的实验载荷：给页 0 的 `0x7C`（4K PHOTO）注入合成 `sub` 值表

> 产物：`out/GX9LDR_NAVSUB.BIN`（GXLD，**9,712 B**，入口 `0x00A13009`，Thumb，`_end=0x00A170B0`）
> sha256：`88cbc4d00f32b922c9ed838e7c2fcc9fe0ae02a00c388970ec31c61236c8e74e`
> 构建：`sh port/gx9/navsub/build_navsub.sh`（全部离线）
> 设计依据：`reports/sub-zero-revive-2026-12-09.md`（A 级）
> 报告：`reports/navsub-2026-12-09.md`
> 证据：`port/gx9/navsub/out/build-info.txt`、`navsub.disasm.txt`、`navsub-unicorn.log`、
> `navsub-sub0.log`、`navsub-subval0.log`、`navsub-subval1.log`

本目录是**纯新增**产物：框架（`plat_gx9.h`、GXLD/链接布局、构建/unicorn 测试骨架）从
`port/gx9/navprobe2/` 复制而来；`navprobe2/` 一个字节都没动（构建脚本出包前后各做一次
目录快照比对，不一致就拒绝出包）。9 个已发布 BIN 与 `repo/` 同样前后各校验一次 sha256。

---

## 0. 一句话

`0x7C` 这行的 `sub` 原值是 0，闸门 `available(0, value)` 必拒，所以 level-2 提交永远静默失败。
本载荷把 `0x05EB0994` 指向一张 24 B 的合成值表 `{0,4,1,0} {3,4,1,0} {FFFF,0,0,0}`，再走
**相机自己的** level-2 分派器 `p_call(0x04270043)`，用 `eep+0x88` bit9 与成功收尾闩锁
`0x061293F8` 判定 case 体是否真的执行，最后把每个改动过的字节恢复。
`SUB0=0`（默认）= 只读基线，**零写**；`SUB0=1` = 七步实验。

---

## 1. 目录里有什么

```
port/gx9/navsub/
  navsub.c                载荷本体：CFG + 只读基线 + 七步实验 + 恢复
  navsub.h                全部地址/常量/CFG 键/日志 token，带出处
  navsub_plat.c           平台层：读、文件、p_call、唯一写助手 ns_store32
  plat_gx9.h              从 navprobe2 逐字节复制的平台头（未改）
  navsub.ld               ENTRY(entry) + INCLUDE ../nova_payload_gx9.ld
  build_navsub.sh         一条命令：编译/链接/确定性/静态契约/unicorn/两张卡/门禁
  check_navsub.py         静态契约（82 条断言）
  test_navsub_unicorn.py  真二进制 + 真固件字节 + 真机 RAM dump（120 条断言）
  parse_navsub.py         日志解析/判据（只读）
  mk_cards_navsub.py      生成两张卡（本地 + 桌面），并跑 check_card_cfg.py
  card/GX9卡-sub表实验-安全/   SUB0=0（只读基线）
  card/GX9卡-sub表实验-提交/   SUB0=1 SUBVAL=0（首飞：表值 0，净变化 0）
  out/                    构建产物与证据
```

**唯一由本任务改动的目录外文件**：`port/gx9/check_card_cfg.py` 的 `RANGES` 增加了两个键
`SUB0`/`SUBVAL`（纯追加，不动任何已有键）。不加这两行，共享检查器会把本载荷的 CFG 判成
“未知键”。改前 sha256 `563151ac…`，本任务改后 `1e019dff…`。之后另一个会话又为 navv14 追加了
`L1A2STEP`（当前 `c68aa6…`），`SUB0`/`SUBVAL` 仍在，两张卡仍 PASS；构建脚本把这种情况降级为
“警告 + 确认两个键仍在”，并记 `tool_concurrent`。

---

## 2. 关键地址（全部来自 A 级报告）

| 名称 | 地址 | 说明 |
|---|---|---|
| 页 0 行表 | `0x05EB08E0` | 32 行 + `0xFFFF`，8 B/行 |
| `0x7C` 行 | `0x05EB0990` | 第 22 行（0-based），`{7C 00 04 01 00 00 00 00}` |
| **`0x7C` 的 sub 字段** | **`0x05EB0994`** | 原值 0；本实验写 `0x03E9F200` |
| 合成值表 | `0x03E9F200` | program 段 FF 空洞；先写 32 B FF，再写 24 B 表 |
| 闸门（Thumb） | `0x0413F891` | `(level,table,item,value)`，level 2 才查 `sub` |
| `lookup` / `available` | `0x0413C7F2` / `0x0413C810` | 行 `+4` 当 u32 指针；条目 8 B，state==4，`0xFFFF` 终止 |
| level-2 分派器（Thumb） | `0x04270043` | 读 `G_BLOCK`，page 0 → `0x0426E066` |
| `G_BLOCK` | `0x0613B0E0` | `+0 page · +2 item · +4 value · +A level · +C table`，长 `0x2C` |
| **硬判据** | `0x03EAF088` bit9 | `0x7C` case 体写这里；原字 `0x071A0000`（bit9=0） |
| 软判据（派生） | `0x0613B5A0` bit9 | `mirror+0x3910`，刷新链会清；只记录/复原，不判 PASS |
| 成功闩锁 | `0x061293F8` | `0x41AFE5E` 的 `str r0,[base,#0x4ac]` 写 1 |
| `dcache_clean` | `0x0432688C` | ARM 模式，偶地址；每次写完清一次 + `dsb sy` |
| **不要碰** | `0x03E9F098` / `0x03E9F0C8` / `0x03EAF000` | 家族 stub 槽 / OSDOFF 跳板 / 设置块 |

---

## 3. CFG

卡根 `a:\NOVAHOLD.CFG`（回退 `a:\HOOKDRAW.CFG`）：

```
PROBE=1          # 兼容键：告诉 check_card_cfg.py 这是探测型载荷，不需要键位映射
SUB0=0           # 0 = 只读基线（默认）；1 = 七步实验
SUBVAL=0         # 0 = 表值 0（净变化 0，首飞）；1 = 表值 3（eep bit9 客观回读）
SETTLE=3000      # 卡挂载后等 UI 起来的时间（ms）
```

`SUBVAL` 是**表值选择位**，不是字面值：

| SUBVAL | 提交的 value | case 体行为（A：`0x0426E92E`） | 判据 |
|---:|---:|---|---|
| 0 | `0x0000` | 走 `0x0401E3A6`，bit9 ← 0（净变化 0） | eep bit9 保持 0 |
| 1 | `0x0003` | 走 `0x0401E3A6`，bit9 ← 1 | eep bit9 读回 1，随后立即清 0 |

> **没有“该行原值表”可挑**：`0x7C` 的 `sub` 原值就是 0（页 0 的 9 个 `sub==0` 行之一），
> 不存在属于它的值表。页 0 其它行的值表确实在 `0x05EB1xxx..0x05EB5xxx`（例如 `0x05EB52A0`
> 属于行 `0x3C`），但不能拿来当 `0x7C` 的“原厂枚举”。所以按报告用固定值。
>
> 为什么不是 `{0,1}`：`value==1`（和 7）在 A 级反汇编里走**屏幕命令分支**
> （`0x0426E930/0x0426E936`），**不经过**位域 setter，所以 value=1 不可能让 eep bit9 变 1。
> 报告 §3.1/§5.2 用的客观值是 3（“bit0=1 且不被 1/7 特判拦截”的测试值），本载荷照此实现。
> **3 不是原厂枚举值**（B 级推断）：本实验只验证“闸门放行 + case 体写 bit9”，不声称 3 在
> 相机 UI 里有对应菜单项。

---

## 4. 七步（严格按报告 §3 的顺序，一步一日志，日志每步 truncate-write 落盘）

```
1  纯读预检   p_call(0x0413F891, 2, 0x05EB08E0, 0x7C, value) -> gate_pre，期望 0
             改前已经是 1 -> abort=pre_ok，零写，放弃实验
2  写表       0x03E9F200 先 32 B 0xFF（先铺终止符），再写 24 B 表；回读 24 B
3  写 sub     0x05EB0994 = 0x03E9F200；回读
4  再预检     同样参数 -> gate_post，期望 1
5  安全提交   G_BLOCK{page 0,item 0x7C,value,level 2,table 0x05EB08E0} -> p_call(0x04270043)
             调用前把闩锁 0x061293F8 清 0；返回后读 1 = 成功收尾 0x41AFE5E 真的跑了
             拒的副作用 0x41A555E 不应进入：同参闸门在上一行已返回 1，且行/sub/表逐字节复核
6  客观回读   0x03EAF088 bit9：value 0 期望 0；value 3 期望 1，读到 1 后立即 RMW 清 0 并复核
7  恢复       0x05EB0994 -> 0；表区 -> 32 B FF；eep -> 基线；mirror bit9 -> 基线；
             G_BLOCK -> 快照；最后逐项复核
```

写序上先写 32 B FF 再写条目，保证**任何中间状态**下 `available` 扫到的第一个 u16 都是
`0xFFFF`（或已写好的条目），不会无界扫出去。表区与 sub 写完都 `dcache_clean` + `dsb sy`。

### 日志词汇（`a:\NOVAHOLD.LOG`）

```
[sub] navsub=1 date=2026-12-09
[sub] cfg sub0=.. subval=.. value=.... settle=.. cfgfile=.. keys=..
[sub] snap row=05EB0990:0104007C00000000 sub=00000000 eep=03EAF088:071A0000 eep_bit9=0 ...
[sub] hole_pre=03E9F200:FFFFFFFF,...（8 个）
[sub] gb=0613B0E0:<0x2C B hex>
[sub] gate_pre=0 expect=0 value=0000
[sub] step2 hole_wr=1 rb=1 w0=01040000 w2=01040003 term=FFFFFFFF writes=..
[sub] step3 sub_wr=1 rb=1 sub=03E9F200 row=0104007C
[sub] step4 gate_post=1 expect=1
[sub] step5 page=0 item=007C value=0000 level=2 table=05EB08E0 call=04270043 ...
[sub] step6 eep=03EAF088:071A0000 bit9=0 expect=0 obj=1 clear=0 rb=0 mirror_bit9=0
[sub] step7 row_ok=1 sub=00000000 hole_ff=1 eep_eq=1 mirror_eq=1 gb_eq=1 writes=..
[sub] abort=none done=1 writes=.. ovf=0 logfail=0
```

失败路径先记 `[sub] fail step=N why=..`，再走 `ns_recover()`，最后记
`[sub] revert sub=.. hole=.. hole_ff=.. eep=.. eep_eq=.. mirror=.. mirror_eq=.. gb_eq=..`
与 `[sub] abort=step_N done=0`。`abort=` 的完整取值：
`pre_row / pre_sub / pre_eep / pre_apply / hole_dirty / pre_ok / step_2 / step_3 / step_4 /
step_5 / step_5_gate / step_6 / step_7 / none`。

---

## 5. PASS 判据

首飞（`SUB0=1 SUBVAL=0`）全部满足才算 PASS：

| 行 | 期望 |
|---|---|
| `step2` | `hole_wr=1 rb=1 w0=01040000 w2=01040003 term=FFFFFFFF` |
| `step3` | `sub_wr=1 rb=1 sub=03E9F200` |
| `step4` | `gate_post=1 expect=1` |
| `step5` | `apply=00000001 rej=0 via=gate_equiv` |
| `step6` | `bit9=0 expect=0 obj=1` |
| `step7` | `row_ok=1 sub=00000000 hole_ff=1 eep_eq=1 gb_eq=1` |
| 末行 | `abort=none done=1` |

第二飞（`SUBVAL=1`）额外要求 `step6 bit9=1 expect=1 obj=1 clear=1 rb=0`，且 `step7 eep_eq=1`。

`mirror_eq` 只作参考：`mirror+0x3910` bit9 是派生字段（报告 §5.1 离线用真固件字节看到刷新链
17 次把它清回 0），不作为 PASS/FAIL 的硬条件；载荷会把它按基线 bit 复原，并单独记录。

---

## 6. 安全边界

1. **`SUB0=0` 全程零写**，这是结构保证而不是注释：
   * 全镜像只有 **1 个** `bl ns_store32`，在 `ns_wr32` 里；`ns_store32` 只被 `ns_wr32` 调用；
     `ns_wr32` 的调用者只有 7 个写路径辅助函数；
   * `entry()` 只在 `if (cfg.sub0)` 分支调 `ns_experiment()`，否则调 `ns_baseline()`；
   * `ns_experiment()` / `ns_recover()` 第一条语句都是 `if (!cfg.sub0) return;`；
   * unicorn 写钩子罩 `0x03E00000..0x0A000000`：SUB0=0 的 5 个场景（缺省、干净、脏表区、
     坏行、pre_ok、闩锁已 1）全部 **0 写**。
2. **fail-closed**：预检（行形状、sub、eep bit9、闩锁形状、表区内容、pre-gate）全部通过才写
   第一个字节；之后任何回读不符立即跳恢复，记 `abort=step_N`。
3. **恢复**：sub 先回 0（先断开指针），再擦表；eep 回基线整字；mirror 只回 bit9；G_BLOCK 用
   进入时的 11-word 快照整体写回；闩锁只有在我们清过 1 的情况下才回 1（基线 0 时保留固件写的 1，
   不抢固件的状态）。
4. **不接管屏幕 / 不改代码 / 不写闪存**：镜像里没有 `0x0480A442`（swap funnel）、
   `0x03E9F098`（near-stub 槽）、`0x03E9F0C8`（OSDOFF 跳板）；没有 p_code_patch / p_ui_call。
5. **天然回滚**：就算不恢复，重启时启动期 memcpy 会把整张菜单模型从 ROM 模板还原（A 级）。
6. **日志写不进去就不动相机**：`entry()` 在 `log_header()` 的第一次 flush 之后检查 `logfail`；
   卡满/只读导致日志写失败时直接返回，连只读基线都不跑（没有证据就不做实验）。

---

## 7. 离线测试（202 条，0 failed）

| 套件 | 条数 | 覆盖 |
|---|---:|---|
| `check_navsub.py` | **82** | 布局/入口/`_end`/`.data`；唯一写助手与调用链；无 hook/无 stub 常量；全部地址材料化；表常量与日志 token；8.3 名字；栈；源码级 SUB0 结构；两张卡 CFG |
| `test_navsub_unicorn.py` | **120** | 真二进制 + 真固件字节 + 真 GXRM dump：SUB0=0 零写；七步日志；G_BLOCK 精确内容；eep bit9 读写；恢复全覆盖；step_2/3/4 失败中止；pre_ok/hole_dirty；确定性；**真固件闸门**与**真固件分派器**的 eep/闩锁行为 |
| 合计 | **202** | 0 failed |

```sh
sh port/gx9/navsub/build_navsub.sh
```

构建脚本还会：两次独立链接逐字节相同；9 个已发布 BIN 的 sha256 前后一致；`repo/` 与
`port/gx9/navprobe2/` 快照一致；`check_card_cfg.py` 构建期间未变。

---

## 8. 两张桌面卡

| 卡 | CFG | 用途 |
|---|---|---|
| `GX9卡-sub表实验-安全` | `SUB0=0 SUBVAL=0` | **先跑**：确认行 `sub=0`、`eep_bit9=0`、表区 FF、`gate_pre=0`；零写 |
| `GX9卡-sub表实验-提交` | `SUB0=1 SUBVAL=0` | 安全档通过后跑：首飞 value 0（净变化 0），看 `apply=1`、`abort=none` |

两张卡的 `NOVAHOLD.CFG` 都过 `python port/gx9/check_card_cfg.py`（PASS）。卡根：
`a:\GX9LDR.BIN`（= 本目录产物）+ `a:\NOVAHOLD.CFG` + `a:\NOVALANG.BIN`。
本地卡在 `port/gx9/navsub/card/`，桌面同名两份。

**顺序不能反**：安全档是提交档的前提；提交档自己也会重新做全部预检，不干净就零写放弃。

---

## 9. 未证清单（真机一次都没跑）

1. **调用上下文**：本载荷从卡挂载回调直接调 level-2 分派器（与 navset 相同）。报告 R8 认为
   固件自己在 UI 任务里调它；从文件系统任务调是否同样有效/安全 **未证**。失败时的表现是
   `apply=0 -> abort=step_5` 并全量恢复；若发生 data abort 则相机重启，RAM 改动随重启还原。
2. **`0x03E9F200` 的 4 KB 页权限**：报告 B+（同 1 MiB 段有写证据，页粒度未证）。若页面只读，
   step_2/3 会 data abort -> 重启；无闪存改动。
3. **`0x061293F8` 在启动期可读**：它被 `0x41AFE5E` 写，GXRM full dump 覆盖该地址且值为 0；
   但“卡挂载回调时一定已映射”未证。若未映射，基线/实验都会在快照处 data abort -> 重启。
4. **`0x03EAF088` bit9 是否会被相机在退出菜单/关机时落盘**：报告 R5 未证。本载荷只在 value=3
   时把它置 1 后立刻清 0；首飞 value=0 净变化为 0，风险最低。
5. **`0x41A555E` 的真机调用计数**：没有代码插桩就没有真正的调用计数。本载荷用
   “同参闸门 immediately before = 1 + 行/sub/表复核不变” 证明拒路径不会被进入，并记
   `rej=0 via=gate_equiv`；离线 mock 侧另有 `rejections==0` 断言。**这是等价证明，不是计数器。**
6. **`0x41AFE5E` 的“计数”**：同一原因，本载荷读的是它写的那个 1-bit 闩锁
   （清 0 -> 调用 -> 读 1），不是调用次数；`apply=1` 只说明“成功收尾至少跑了一次”。
7. **其它固件版本**：只有 V1.5 一份镜像做过负面证明。

---

## 10. 与任务书的三处口径修正（以 A 级报告为准）

1. **`gate_pre` 期望值**：任务书写“期望 1（改前是 0）”，但同一句又要求“改前就是 1 -> abort=pre_ok”。
   实现按后者：改前 `gate_pre` **期望 0**；`gate_post` 期望 1。若改前就是 1，零写、`abort=pre_ok`。
2. **表值**：任务书写“挑不到就用固定 {0,1}”，但第 6 步要求 bit9==1，而 A 级反汇编证明 value=1
   走屏幕命令分支、不写 bit9。实现用报告 §3.1 的 **{0,3}**，`SUBVAL` 选表项（0->0，1->3）。
3. **“0x41AFE5E 计数增加”**：做到的是**事件闩锁**（0->1），不是调用计数；理由见 §9.5/9.6。

---

## 11. 一句话操作

```
安全档：插卡 -> 开机 -> 等 6 秒 -> 关机 -> 取卡 -> parse_navsub.py NOVAHOLD.LOG
        看 readonly=1 writes=0、gate_pre=0、eep_bit9=0、hole_pre 全 FF。
提交档：换卡 -> 开机 -> 等 10 秒 -> 关机 -> 取卡 -> parse_navsub.py NOVAHOLD.LOG
        看 gate_post=1、apply=1、step6 obj=1、step7 全 1、abort=none done=1。
第二飞：提交档 CFG 改 SUBVAL=1 -> 看 step6 bit9=1 clear=1 rb=0、step7 eep_eq=1。
```
