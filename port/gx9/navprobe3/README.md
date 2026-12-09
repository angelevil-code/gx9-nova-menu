# navprobe3 — GX9 菜单探针 v3（写 2 字节 My Menu 列表，让固件自己拷行）

> 产物：`out/GX9LDR_NAVPROBE3.BIN`（GXLD，**15,452 B**，入口 `0x00A13009`，Thumb，
> sha256 `c9b676598ef92c6a7bcbf4d3093777dfeaf46493054bd780cfa4c4591cd8194b`）
> 构建：`sh port/gx9/navprobe3/build_navprobe3.sh`（全部离线，一条命令跑完全部门禁）
> 解析：`python port/gx9/navprobe3/parse_dump.py NOVAHOLD.LOG`
> 证据：`port/gx9/navprobe3/out/build-info.txt`、`navprobe3.disasm.txt`、`navprobe3-unicorn.log`、
> `navprobe3-mymenu.log`、`navprobe3-rebuild.log`

本目录是**纯新增**产物：从 `port/gx9/navprobe2/` 复制后修改，**navprobe（v1）与 navprobe2（v2）
一个字节都没动**。构建脚本在出包前后各算一次两个目录的 sha256 并硬校验（值写在
`out/build-info.txt` 的 `v1_navprobe_sha256=` / `v2_navprobe_sha256=`）。

---

## 0. 一句话

页 `0x15`（`0x05EB9660`）= **My Menu**，每次 `MenuRefreshStates` 末尾都被 `0x041386CC(1)` 按
**`0x0613B9F4` 起的 23 个 u16 列表项**重建；所以 v2“往空槽写 8 字节”在开菜单时必被覆盖。
v3 改为**只写 2 字节** `0x0613B9F4 = 0x0019`，让固件自己把**页 0 的真实行**
（含 sub `0x05EB5240`、含标题）整 8 字节拷进 My Menu 第 0 行。

---

## 1. 为什么改（A 级证据，详见 `reports/menu-draw-2026-12-09.md` §5）

| 事实 | 证据 |
|---|---|
| 页 `0x15` 的 23 个槽由 `0x041386CC(1)` **重建** | 反编译循环 `for i in 0..22` + 池 `0x0413895C = 0x05EB9660` |
| 重建源 = 列表 `0x0613B9F4`（23×u16）+ 6 张源页表（页 0/9/1/2/3/0x13） | 池 `0x0413893C = 0x06137C90`（+0x3D64 = `0x0613B9F4`）、池 `0x04138958` |
| 调用边 = `MenuRefreshStates` 尾部 `0x0413E9D2 movs r0,#1 ; 0x0413E9D4 bl 0x041386CC` | 6 字节 `01 20 F9 F7 7A FE`，本载荷**每次飞行都读一遍**并打 `mybuild=… ok=` |
| 真机 dump 里列表全是 `0xFFFF` | `out/ramdump/GX9RAM.BIN` 的 `0x0613B9F4` 起 46 字节 = 46×`FF`（**23 项全空**） |
| 页 0 的真实行 = `19 00 04 01 40 52 EB 05` | 同一 dump `0x05EB0928`（页 0 表第 **9** 行） |
| 页 `0x15` = 23 个零槽 + `F7 00 04 01 00 00 00 00` | 同一 dump `0x05EB9660`（本载荷把前 `0xC0` 字节读出来对比） |

⇒ **注入位置从“页 `0x15` 的 8 字节行”改成“`0x0613B9F4` 的 2 字节列表项”**。写入后下一次
`MenuRefreshStates`：builder 在 6 张源表里找 id `0x0019` 的行 → 校验源页可用性与行 state==4 →
把该行**整 8 字节**拷进 slot 0。**sub、state、标题全部是相机自己的真值**，我们一个都不发明。

---

## 2. 目录里有什么

```
port/gx9/navprobe3/
  navprobe3.c                载荷本体（只读证据 + 列表注入/复检/看护/回滚）
  probe.h                    全部地址/常量/规则，带出处（MYL_* / P15_* / GB_* / BLD_* / PRE_* / MRS_*）
  probe_plat.c               只读平台层（唯一写助手 probe_store16，一条 strh）
  plat_gx9.h                 与 v1/v2 逐字节相同的平台头
  navprobe3.ld               ENTRY(entry) + INCLUDE ../nova_payload_gx9.ld
  build_navprobe3.sh         一条命令构建 + 全部门禁
  check_navprobe3.py         静态契约（98 条断言）
  test_navprobe3_unicorn.py  真二进制 + 真固件字节 + 真机 RAM dump（122 条断言）
  parse_dump.py              日志解析器（v3 感知：mylist / p15 / gblock / mymenu_*）
  card/GX9卡-探针v3-安全/      MYMENU=0（只读），窄扫描
  card/GX9卡-探针v3-我的菜单/  MYMENU=1 REVERT=1 WATCH=6000，窄扫描
  out/                       构建产物与证据
```

卡根：`a:\GX9LDR.BIN`（= 本目录产物，改名）+ `a:\NOVAHOLD.CFG` + `a:\NOVALANG.BIN`（沿用旧卡）。

---

## 3. 只读部分（`MYMENU=0` 也全部执行）

沿用 v1/v2 的九块 dump、模板比对、G_BLOCK 扫描、`presit` 断电存活检测，**新增四组**：

| 新增 | 地址/长度 | 日志 |
|---|---|---|
| My Menu 列表 | `0x0613B9F4` / `0x2E`（读 `0x30`，用 `0x2E`） | `[probe] mylist=FFFF/FFFF/… (23)` + `[hex]` 块 |
| 页 `0x15` 视图 | `0x05EB9660` / `0xC0`（23 槽 + 活行 `F7`） | `[probe] p15=… (8 rows of 8)` + 块；注入前后各一次 |
| G_BLOCK 双胞胎 | `0x0613B0E0` / `0x2C` | `[probe] gblock page=… item=… value=… level=… table=…` + 块 |
| 重建调用边 | `0x0413E9D2` / 6 字节 | `[probe] mybuild=0413E9D2:0120F9F77AFE orig=… ok=1` |

`presit` 与 v2 完全相同：四个站点各读 4 字节，`0=ORIG / 1=我们的补丁字 / 2=其它`；
**任一非 0 ⇒ 注入档 `mymenu_refuse=0x47`、零写**。这些读取都在 settle、样点和长扫描之前，
并且立刻 truncate-write 落卡（中途 data abort 也保得住）。

---

## 4. 注入（`MYMENU=1`）：2 字节、四道闸、500 ms 复检、看护、回滚

### 4.1 四道闸（任一不过 = 拒绝 + **零写**）

| 闸 | 条件 | 拒绝码 |
|---|---|---|
| 0 | 四个 `presit` 站点全部 `code=0` | `0x47` |
| 1 | 23 项列表**全空**（全 `0xFFFF`；前 4 项单独判，便于区分“未初始化/用户列表”） | `0x41` |
| 2 | 页 0 表 `0x05EB08E0` 里**存在** id `0x0019`（扫到 `0xFFFF` 终止，记下标） | `0x42` |
| 3 | 列表自闸 1 读完之后**没变** | `0x43` |
| 4 | 2 字节写**读回**一致 | `0x44` |
| 回滚 | 当前项仍是 `0x0019` 才写回 `0xFFFF` | `0x45` |

> 为什么闸 1 查全部 23 项而不只是前 4 项：只要用户 My Menu 里**已有任何一项**，我们覆盖
> item 0 就是破坏用户数据。前 4 项用于日志区分原因（`list_head_not_empty` / `list_not_empty`），
> 全部 23 项才是拒绝依据。

### 4.2 写

```
probe_store16(0x0613B9F4, 0x0019)        // 唯一的一条 strh
dcache_clean(0x0613B9C0, 0x40)           // 2 字节落在 0x0613B9C0 起的 64 字节窗口内
dsb sy
readback = p_peek16(0x0613B9F4)          // 必须 = 0x0019
```

`0x0613B9F4` 不是 32 字节对齐（`0x14 mod 0x20`），而 GX9 的 `dcache_clean` 是按 MVA 清行的
循环，所以清的是**包住它的对齐 64 字节窗口 `0x0613B9C0`**（同时覆盖 32/64 字节两种 cache line），
绝不把非对齐地址交给它。

### 4.3 时机：先写、后看护（这一段是 v3 与 v2 最大的流程差异）

v2 把实验放在 dump 之后；v3 放在**只读块之后、settle 之前**：

```
entry → 只读块（presit/mrs/mybuild/mylist/p15/gblock）→ flush
      → mymenu_try(early)：四道闸 → 2 字节写 → 500 ms 复检（列表 + slot0）→ 必要时重写一次
      → settle 3000 ms → 3 个样点（每 1 s）→ 扫描 → 九块 hex
      → （若早段被瞬时闸拒绝）mymenu_try(late) 重试一次
      → mymenu_watch：默认 6000 ms，每 250 ms 轮询 slot0（有界：步数 + p_ticks 双保险）
      → p15_post + mymenu_late（最后一次列表/slot0 读取）
      → mymenu_revert（REVERT=1 时写回 0xFFFF）
      → footer → flush → return
```

原因：**`mymenu_slot` 这个最强成功信号只有在固件自己重建过之后才出现**，而重建发生在“开菜单”
那一刻。若按 v2 的时机（dump 完后才写、500 ms 后就回滚），操作者几乎不可能在 0.5 s 内按到
MENU。v3 让列表在**整个飞行期间**保持 `0x0019`，操作者有 settle 3 s + 样点 3 s + 看护 6 s
≈ **12 秒**的窗口去开 MENU →「我的菜单」。早段若因为列表还没初始化（`0x41`）被拒，会在
dump 之后**再试一次**（只重试一次，且 `0x47/0x42` 属于永久拒绝不重试）。

> 代价：`MYMENU=1` 的飞行比 `MYMENU=0` 多约 0.5 s（500 ms 复检）+ 最多 6 s（看护）。
> 安全档 `MYMENU=0` 完全不受影响（不进入 `mymenu_try`，第一时间返回）。
> `WATCH=0` 可以关掉看护（复检仍然照做）。

### 4.4 复检（`C`）与“最强成功信号”

500 ms（`dly_tsk`，不忙等）后读 **23 项列表 + slot0 的 8 字节**：

* 列表 item0 还是 `0x0019` → `ok=1`；
* 列表被改回全 `0xFFFF` → `mymenu_reset=1`，**重写一次**（只一次），再等 500 ms 复检；
* 列表变成别的值 → `mymenu_reset=0 ok=0 why=list_not_ours`，**绝不覆盖**（fail-closed）；
* slot0 的 id == `0x19` → 打印
  `[probe] mymenu_slot=19 state=4 type=1 sub=05EB5240 at=recheck|watch`
  —— 这是**固件自己**把真实行拷进去的证据（不是我们写的）。

---

## 5. 日志格式（新增行）

```
[probe] mylist=FFFF/FFFF/…/FFFF (23)
[probe] p15=0000000000000000,… (8 rows of 8)
[probe] gblock page=0000 item=0000 value=0000 level=0 table=00000000
[probe] mybuild=0413E9D2:0120F9F77AFE orig=0120F9F77AFE ok=1
[probe] mymenu_src id=0019 idx=9 state=4 type=1 sub=05EB5240
[probe] mymenu_write addr=0613B9F4 val=0019 readback=0019 ok=1
[probe] mymenu_recheck list=0019/FFFF/…/FFFF slot0=0000000000000000 ok=1 round=1
[probe] mymenu_reset=1 rewrite=1
[probe] mymenu_slot=19 state=4 type=1 sub=05EB5240 at=watch
[probe] mymenu_watch=1 ms=6000 step=250
[probe] mymenu_late ok=1 steps=24 found=0
[probe] mymenu_revert=ok retry=0 readback=FFFF
[probe] mymenu_refuse=0x41 reason=list_not_empty
[probe] mymenu_writes=2 mymenu_rewrite=0 mymenu_reset=0 mymenu_slot_seen=1 mymenu_refuse=0x00
```

`mylist_final=` 是回滚后的列表（应为全 `FFFF`）。`p15_post=` 是回滚前的页 `0x15` 视图
（若固件已重建，slot0 就是真实行）。解析器会把 `mymenu_slot=` 与日志**自己带的
`p15_post` 字节**作交叉核对（说 19 就必须真是 19），并且拿 **entry 时的 `p15v_pre`** 判因果：
如果 entry 时 slot0 就已经是这一行，说明它是**上一趟留下的**，解析器会明确写
`!! slot0 ALREADY held this row at entry` 并把它算作 problem，而不是当成“本次重建成功”。

---

## 6. 安全边界

* **`MYMENU=0`**：`mymenu_try()` 第一句 `if (!cfg.mymenu || my_armed) return;`，且它的两个调用点
  都在 `if (cfg.mymenu …)` 里；`probe_store16` 只被 `mymenu_put` 调用，`mymenu_put` 只被
  `mymenu_try`（安装 + 一次重写）和 `mymenu_restore`（回滚）调用。静态检查 B1–B14 钉死这条链，
  unicorn 写钩子罩住 `0x03E00000..0x0A000000`：`MYMENU=0` 全程 **0 写**（N1.3）。
* **只写 2 字节**：全镜像唯一的 `strh` 是无偏移的 `strh r1,[r0]`；不碰 `0x05EB9660`、不碰任何
  表、不碰终止符。`MYMENU=1` 的写审计只允许 `(0x0613B9F4, 2 字节)`（N3.1/N3.2/N10.4）。
* **fail-closed**：每个循环有界；每次失败都是一行日志然后走回滚/返回；列表不空、源行不在、
  列表被别人改过、读回不一致都**直接拒绝**；回滚前先确认“还是我们的”。
* **不接管屏幕**：`0x0480A442` 只读 4 字节（presit），没有任何分支指向它；`0x03E9F098` /
  `0x03E9F0C8` 不在镜像里。
* **唯一真实风险**：6 MiB 扫描碰到未映射页 → data abort → 相机重启（无写、无损坏）。两张卡
  都已把扫描收窄到 `0x06130000..0x06140000`。

---

## 7. 测试（全部离线）

| 套件 | 条数 | 跑什么 |
|---|---|---|
| `check_navprobe3.py` | **98** | 布局；唯一写助手与它的调用链（1/1/2/1/2/3/1/2）；`mymenu_put` 的 store+clean+dsb；无 v2 行写手（`probe_store32`/`inj_*`）；禁用符号；stub 常量缺席；24 个地址确实被 materialise；日志 token；8.3；栈；四个 ORIG/四个补丁字/MRS/调用边 6 字节 |
| `test_navprobe3_unicorn.py` | **132** | 真二进制 + 真固件字节 + 真机 RAM dump：`MYMENU=0` 零写、四组新证据逐字节对上 dump、模板比对、候选重算；`MYMENU=1` 只 1 条 2 字节写、不碰页 0x15、500 ms 复检、重置→重写一次、外来值→不覆盖、`mymenu_slot`（复检命中 / 看护命中）、`DUMPMENU=0`、`WATCH=0`、调用边不符、确定性、预算/窄扫描、两张卡 CFG |
| 合计 | **230** | 0 failed |

```sh
sh port/gx9/navprobe3/build_navprobe3.sh
```

构建脚本还会：两次独立链接逐字节相同；9 个已发布 BIN 的 sha256 前后一致；`repo/` 快照一致；
v1 与 v2 两个探针目录 sha256 前后一致；两张卡的 CFG 都过 `port/gx9/check_card_cfg.py`。

---

## 8. 两张桌面卡

| 卡 | CFG | 用途 |
|---|---|---|
| `GX9卡-探针v3-安全` | `MYMENU=0 REVERT=1`，窄扫描 | **先跑这张**：拿 `presit` 判定 + 列表/页 0x15/G_BLOCK 基线 |
| `GX9卡-探针v3-我的菜单` | `MYMENU=1 REVERT=1 WATCH=6000`，同窄扫描 | 只有 `presit` 全 0 才跑；列表项在飞行期间保持 `0019`，退出前写回 `FFFF` |

**操作顺序**（`我的菜单` 卡）：

1. 插卡 → 开机 → 等相机起来（约 5–6 秒）。
2. **在 6–12 秒内按 `MENU` → 进「我的菜单 / My Menu」**。
   （载荷此刻仍在跑：它把列表项设置了约 12 秒；开菜单会触发 `MenuRefreshStates` →
   `0x041386CC(1)` → 把页 0 的 i.Dynamic 行整 8 字节拷进 My Menu 第 1 行。**第一行应该出现
   i.Dynamic 的标题和当前值**。）
3. 关机 → 取卡 → `python port/gx9/navprobe3/parse_dump.py NOVAHOLD.LOG`。

判据（按强度）：

| 日志 | 含义 | 强度 |
|---|---|---|
| `mymenu_slot=19 state=4 type=1 sub=05EB5240` **且** `page 0x15 at entry: slot0=00 00 …` | **固件自己的 builder** 把真实行拷进了 slot 0 | **最强**（结构层已被真机证实） |
| `mymenu_slot=…` 但 entry 时 slot0 已经是这一行 | 上一趟留下的（RAM 不清零），**不能**证明本次重建 | 需要重跑（或先看 `p15v_pre`） |
| `mymenu_recheck … ok=1` + `mymenu_revert=ok` | 2 字节写生效、500 ms 后仍在、干净回滚 | 强（“写进去/可以回滚”已证实） |
| 屏幕上 My Menu 第一行的标题/值 | 文案/绘制层也通了 | 视觉确证（不在日志里） |
| `mymenu_refuse=0x41/0x42/0x47` | 闸拒绝（列表非空 / 无 0x0019 / 断电补丁残留） | 需要先解释再飞下一次 |
| 没有 `mymenu_slot` 但 `ok=1` | 列表写成功，但飞行期间没人开菜单 | 正常：**重跑一次，记得按 MENU** |

---

## 9. 未证实 / 下一步

1. **真机未跑**：本目录的一切结论要么是静态（A 级反编译/调用边），要么是离线 unicorn 复算。
   `mymenu_slot` 从来没在真机上出现过——它的“出现条件”是本报告推断的。
2. **`MenuRefreshStates` 的触发时机**来自调用边（进入菜单），没有在真机上逐帧观测过；
   若操作者在载荷结束**之后**才开菜单，列表已回滚成 `FFFF`，看不到行（日志会显示 `ok=1` 但
   没有 `mymenu_slot`）。
3. **My Menu 列表的初始化时刻**：真机 dump 显示 entry 时列表已是 `0xFFFF`；但如果某些固件版本
   在更晚才初始化，早段会被 `0x41` 拒绝并自动在 dump 后重试一次（日志里两条 `mymenu_refuse`）。
4. 下一步（需要真机数据）：先跑安全档拿基线，再跑我的菜单档；如果拿到 `mymenu_slot=19`，
   结构层闭环，剩下的是“绘制/文案”层；如果 `MYMENU=1` 被 `0x41` 永久拒绝，说明列表在 entry
   时还没有初始化，应把 `mymenu_try(early)` 改成纯 late。
