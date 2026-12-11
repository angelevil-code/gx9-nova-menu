# navv18 — 写入门控（只放开被证明"提交后不碰别的字段"的行）

> 2026-12-11 · 交付目录 `port/gx9/navv18/` · 发布物 `out/GX9LDR_NAVV18.BIN`
> 父版本 navv17（`out/GX9LDR_NAVV17.BIN`，sha256 `a559b7df…da4a`，只读输入）
> 白名单依据：`reports/sidebar-whitelist-2026-12-11.md` + `out/sidebar-whitelist/whitelist.json`
> ABORT 依据：`reports/abort8-2026-12-11.md`

---

## 0. 一句话结论

navv17 的相机页 0 / 页 9 对 38 条写路径**全都能提交**；其中 navv14 只能在日志里事后记录侧写。
**navv18 改成白名单门控：只有 13 条被实测证明"提交只动自己字段 + 自己的 eep 副本、写回原值
能复原"的行，才允许调用固件 dispatcher；其余 25 条一律只预览。** 被门控拒绝时**不写 G_BLOCK、
不调用 dispatcher、字段一个字节不变**，日志记 `ok=0 why=notwhitelisted class=<类别>`。
每一条开放行的提交仍照跑 navv14 的 `eep_audit`，并减去本行自己的字节：一旦有越界字节就
**立刻用原值 best-effort 回滚**，日志记 `ok=0 why=sidebar side=N rb=1 at=<地址>`。

`REAL=0` 与 navv17 逐字节等价（`test_navv18_equiv.py`：帧、日志、patch 字、store 审计、卡文件）。

---

## 1. 与 navv17 的关系

```
navv17（只读输入）                         navv18（本目录）
├─ 菜单/钩子/页模型/LUT/语言包          →  逐字节相同
├─ page0_live.c / page9_live.c          →  + 白名单门控、own-byte 审计、sidebar 回滚
├─ navanav.c                            →  + WHITELIST_STRICT 解析/锁存、wl=/strict= 日志、toast
├─ ui.c / page0_page.c / pages_v11.c    →  + 值后面的 " *"、按类别说明的 help
├─ whitelist.c / whitelist.h            →  新增：白名单表 + 四个拒绝类别
├─ check_navv18.py                      →  新增：静态检查
├─ navv18_harness.py                    →  navv17_harness 的机器（未改行为）
├─ test_navv18_whitelist.py             →  新增：38 条写路径 × 行为
├─ test_navv18_equiv.py                 →  新增：REAL=0 vs navv17 逐字节
└─ test_navv18_evidence.py              →  新增：13 条白名单行重跑真 dispatcher
```

- navv17 及以下、`repo/`、`_todo.json`、`CURRENT.md`、其他卡包均未改动。
- 已发布 BIN（novahold/novanav 五个 + navv2..navv10）与 navv11..navv17 的 sha256 在构建前后
  各校验一次（`build_navv18.sh`）。
- `verify_all.sh` 未改（lead 维护；navv18 的测试由 `build_navv18.sh` 跑）。
- 语言包：`out/NOVALANG_NAVV18.BIN` = navv17 的语言包（75,008 B，
  `7a5365dd…fc1f`）。navv18 新增的界面文字是英文源串（与 navv10..navv17 的相机页字符串一样，
  中文包未收录 → 中文卡上回落英文），没有改动语言包。

---

## 2. 白名单从哪来、怎么变成代码

`out/sidebar-whitelist/build.py` 用**真固件**（`out/gx9_dec/03_program.bin`，sha256
`72f1c906…c65c`）+ **真 GXRM dump**（`out/ramdump/GX9RAM.BIN`，`1e7d6cf8…ade2`）+ **真 level-2
dispatcher**（`p_call(0x04270043)`）逐条提交，没有任何 mock setter。38 条写路径的结果：
**CLEAN 13 / SIDEBAR 3 / ABORT 22**。

`whitelist.c` 的表就是这份 JSON 的 `summary.per_page["0"]/["9"]`（逐条对拍在
`check_navv18.py` C1 与 `test_navv18_evidence.py` V1）：

| 类别 | 条数 | 行 | 处理 |
|---|---:|---|---|
| **whitelist** | **13** | 页0：`0016 0029 0018 0090 0017 007E`；页9：`0029 00A4 007E 0035 002D 0022 007F` | **允许提交** |
| blacklist | 3 | 页0 `000A`、`001A`；页9 `000A` | 拒绝；提示"会改动其它设置" |
| waitbench | 7 | 页9 `0027 005B 007B 0025 0019 002A 0006` | 拒绝；等真机台架 |
| unproven | 2 | `0007`（两页） | 拒绝；值编码本身未证 |
| preview | 13 | 其余页0 写路径 | 拒绝；未认证 |

判定口径（报告 §1/§3.6）：**CLEAN** = 变化字节只落在该行声明字段（位域只动自己那一位）+ 该
字段的 eep 副本；**写回原值后**本行字段与所有侧写字节复原。任何别的字节 → SIDEBAR。

### 2.1 两种计数口径：`WHITELIST_STRICT=0/1`

- `0`（默认，13 条）：判据 = 字段 + 侧写字节都复原。
- `1`（12 条）：页 9 去掉 `0x0022 Wind Cut`。dump 里它的 eep 副本 `0x03EAF09E=04`、镜像
  `0x0613B5B6=00` **提交前就不一致**；写回原值时 eep 也被同步成 `00`。字段与侧写字节能复原，
  但两块 664 B 不再逐字节等于提交前（`revert.residual=["0x03EAF09E:04:00"]`）。
  "要求两块逐字节复原"的卡就把 CFG 改成 `WHITELIST_STRICT=1`。

日志第一行就有 `wl=13 wl0=6 wl9=7 strict=0`（或 `wl=12 … strict=1`），不会让读者猜口径。

### 2.2 为什么 22 条 ABORT 一条都不放

- abort8 已把 22 条定性为**模拟器侧**（21 条 RAM 句柄 `+8` 指针为 0 → 零填充滑行；1 条 NEON
  `bzero` 不解码），补桩后页 9 能有 10 条闭环。**补桩是我们自己写的代码，不是固件证据。**
- `completed` 与"值已落盘"是**两个判据**：`--mmio off` 的 16/16 abort 里，除 row 13 外每行
  mirror 字段其实已经变了（写在前、撞 MMIO 读在后）。所以"abort 数"不能当"没写"的证据。
- ABORT 行的 handler 尾部没跑 → 侧写**无法认证**。白名单宁少不多：它们保持预览，等真机台架。

---

## 3. 门控实现（代码位置）

| 文件 | 改动 |
|---|---|
| `whitelist.c/.h` | 25 行显式表（13 OK + 3 BLACK + 7 WAIT + 2 UNPROV，其余 PREVIEW）；`wl_class()/wl_open()/wl_count()/wl_strict()` |
| `page0_live.c` `p0_commit()` | 参数检查后、`p0_wr++`/`ea_begin()`/`p0_call()` **之前**：`klass = wl_class(0, id)`，非 OK 直接 `why=notwhitelisted` + event + 返回 0 |
| `page9_live.c` `p9_commit()` | 同上（`WL_PAGE9`） |
| `p0_commit_core()/p9_commit_core()` | 防御性二查（`if (klass != WL_OK) return 0;`），UIQ 队列里的 job 也绕不过去 |
| `p0_row_value_locked()/p9_row_value_locked()` | 菜单 `*` 谓词：只有"有值 case 且不在白名单"的行返回 1；`sub==0` 行返回 0（维持 level-1 行为） |
| `ui.c row()` | 值右对齐位置左移星号宽度，在值后面画 `*`；白名单行仍走原来的单次 `g_textb_r`，像素与 navv17 相同 |
| `page0_page.c / pages_v11.c` | help 按类别给原因（blacklist/waitbench/unproven/strict/preview） |
| `navanav.c` | 解析/锁存 `WHITELIST_STRICT`；REAL=1 日志加 `wl= wl0= wl9= strict= bl= wb= unproven=`；toast 按类别；`p0side=/p9side=` 改为**安全计数**（越界字节数），总变化字节数保留为 `p9chg=` |

### 3.1 侧写双保险（每次开放行提交都跑）

1. `p0_call()/p9_call()` 内照旧 `ea_begin() … ea_end()`（navv14 的 664 B×2 审计）。
2. 调用前后各读一次本行自己的字段（D8 1 B / D16 2 B / 位域 4 B 字）在镜像和 eep 两份里的值；
   `side = ea_count() - 本行实际变化的自己的字节数`；位域再加一条"除自己那一位外有变化就算 side"。
3. `side != 0` → 立即 `p0_call/p9_call(2, id, 原值)` 做 best-effort 回滚，写
   `p0wr id=… v=… back=… ok=0 why=sidebar side=N rb=1 at=<第一个越界地址>`；
   页面级汇总写 `p0side=/p9side=`。回滚本身也走真 dispatcher，失败不掩盖。
4. `side == 0` 的成功行写 `ok=1 side=0`——"0"是可 grep 的断言，不是"没写"。

### 3.2 界面语义

| 行类别 | 菜单 | SET→改值→SET 确认 | 提示 |
|---|---|---|---|
| 白名单（13/12） | 值后无标记 | 允许；真调用 dispatcher；读回复核 | 失败才提示 "Not applied" |
| blacklist（3） | 值后 `*`；help="Not opened: this write changes other settings" | **0 次调用**；字段不变 | "Changes other settings: not opened" |
| waitbench（7） | 值后 `*`；help="Waitbench: write not proven yet, not opened" | 0 次调用 | "Not bench-proven yet: not opened" |
| unproven（2） | 值后 `*`；help="Value encoding unproven: not opened" | 0 次调用 | "Value encoding unproven: not opened" |
| strict（仅 strict=1 的页9 `0x0022`） | 值后 `*`；help="Strict mode: write-back is not byte-identical" | 0 次调用 | "Strict mode: not opened" |
| preview（其余） | 值后 `*`；help="Preview only: this build opens no write here" | 0 次调用 | "Not opened in this build" |
| `sub==0`（GATE/NONE） | 与原版相同（NONE 行名后 `*`） | 维持原行为：level-1 打开相机自己的界面 | 原提示不变 |

**用户在写卡上按 SET 一个非白名单行会发生什么**：SET 进入改值界面（只是显示），再按 SET 确认时
不写 G_BLOCK、不调用 dispatcher，字段保持相机实际值，提示行显示上表的中/英提示（英文源串），
日志 `ok=0 why=notwhitelisted class=<类别>`。白名单行的行为与 navv17 完全相同（多一行 `side=0`）。

---

## 4. 日志格式（REAL=1 新增/变化）

```
wl=13 wl0=6 wl9=7 strict=0 bl=3 wb=7 unproven=2       # 本卡开放 13 行；类别计数
real=1 p0rd=… p0wr=… p0wrok=… p0l1=…
p0wr id=0016 v=0001 back=0001 ok=1 side=0              # 开放行成功
p9wr id=000A v=0002 back=0001 ok=0 why=notwhitelisted class=blacklist
p9wr id=0035 v=0001 back=0000 ok=0 why=sidebar side=1 rb=1 at=0613B5C1
p0side=0 p9side=1 p9chg=1 0613B61D:01:00; p9x=0 p0x=0
```

- `p0side=/p9side=` 是**越界字节数**（安全数，0 = 干净）；navv14 的同名字段曾把本行自己的字节
  也算进去（干净提交也显示 2），navv18 明确改成安全数，并把总数保留为 `p9chg=`。
- `class=` 取值：`whitelisted / blacklist / waitbench / unproven / strict / preview`。
- `at=` 是第一个越界地址（最多 16 个命名字节内）；`rb=1` 表示已发起回滚。

---

## 5. 验证（离线，真固件字节）

`build_navv18.sh` 依次运行：

| 套件 | 内容 | 断言数 |
|---|---|---:|
| `check_navv18.py` | 表 vs JSON、门控在 p_call 之前、strict 只针对 0x0022、own-byte 审计、无新持久写 | **84** |
| `test_navv18_whitelist.py` | 38 条写路径逐条（13 成功 / 25 零调用）、strict 13/12、黑名单、waitbench、sub==0、值标记渲染、操作员路径 toast、侧写回滚打桩 | **392** |
| `test_navv18_evidence.py` | 13 条白名单行重跑**真 dispatcher**：字段变、侧写 0、回读一致、写回复原；22 ABORT 不入表 | **117** |
| `test_navv18_equiv.py` | REAL=0 vs navv17：帧/日志/patch 字/store 审计/卡文件逐字节；strict 键在 REAL=0 惰性 | **75** |
| 继承套件 | `test_lut3d_pack.py`、`test_lut3d_hook.py`、navv12/navv11 发布守卫 | 继承 |

离线验证覆盖了任务要求的 8 条（含"侧写强制回滚路径"：给 mock dispatcher 加钩子写一个非本行
字节 → 断言 `why=sidebar side=1 rb=1 at=`、字段回滚到原值、第二次调用为原值）。

**真机未跑**：以上全部是固件字节 + GXRM dump + unicorn。白名单行在真机上是否同样只动自己
字段：**未证**。菜单显示、真机写盘、eep 落盘时机也都**未证**。

---

## 6. 构建与复算

```sh
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/navv18/build_navv18.sh          # 全量：编译 + 静态检查 + 4 个套件 + 封尾 + 两张桌面卡
```

```sh
# 只重跑白名单行为
PYTHONIOENCODING=utf-8 python port/gx9/navv18/test_navv18_whitelist.py \
    --bin port/gx9/navv18/out/navv18.sealed.bin
# 只重跑真 dispatcher 证据
PYTHONIOENCODING=utf-8 python port/gx9/navv18/test_navv18_evidence.py
```

| 文件 | 内容 |
|---|---|
| `port/gx9/navv18/` | 本目录（全部源码 + 测试） |
| `out/GX9LDR_NAVV18.BIN` | 封尾发布物，243,332 B（裸包 243,292 B + 40 B GX9S），sha256 `effaaf29…7f3fd3` |
| `out/NOVALANG_NAVV18.BIN` | navv17 的语言包（75,008 B，逐字节相同，`7a5365dd…fc1f`） |
| 桌面 `GX9卡-navv18-白名单写/` | `REAL=1 P9REAL=1 WHITELIST_STRICT=0`，13 条可写 |
| 桌面 `GX9卡-navv18-零写/` | `REAL=0`，与 navv17 的零写飞行逐字节相同 |
| `reports/navv18-2026-12-11.md` | 交付报告 |

---

## 7. 未证 / 边界（明说）

- **真机没跑**：全部结论来自固件字节、GXRM dump 与 unicorn；白名单行在真机上的行为未证。
- **一行只测一个合法值**：`sidebar-whitelist` 只提交了每行"第一个 state==4 且不同于当前"的值；
  换别的值是否同样干净，报告 §9 明确未证。本版没有外推这些值；换值前应重跑
  `out/sidebar-whitelist/build.py` 对应行。
- **ABORT 尾部**：22 条只测到 abort 前；真机尾部是否再写、写什么，未证。补桩闭环不等于
  固件行为，故不开放。
- **eep 落盘**：`0x03EAF000` 是 RAM 设置块，何时写进非易失存储未证；按"会持久化"对待。
- **MMIO 全 0**：离线两个 MMIO 页为 0；真机寄存器值可能让 dispatcher 走不同分支。own-byte
  审计 + 回滚就是为这种"真机与 dump 不同"准备的，但它只能回滚本行的值，不能证明副作用为零。
- **UIQ=1 未在写卡默认开启**：本卡走 navv10 的直接 level-2 调用（与 38 行实测同一路径）。
  UIQ=1 的队列路径未在写卡上验证，留给需要的人单独跑。
- **语言**：navv18 新增的提示/help 是英文源串；现有中文包未收录，中文卡上这些新串回落英文
  （与 navv10..navv17 相机页字符串同一现状）。
