# navv19 — navv18 + 两处真机暴露的修复（不再被自己的旧钩子字拒、提交不再等 Fn2 才落盘）

> 2026-12-11 · 交付目录 `port/gx9/navv19/` · 发布物 `out/GX9LDR_NAVV19.BIN`
> 父版本 navv18（`out/GX9LDR_NAVV18.BIN`，sha256 `effaaf29…f3fd3`，只读输入）
> 两处问题的真机证据：`reports/navv19-2026-12-11.md` §1
> 既有白名单依据：`reports/sidebar-whitelist-2026-12-11.md` + `out/sidebar-whitelist/whitelist.json`

---

## 0. 一句话结论

navv18 的写入门控（13 条白名单行）、REAL=0、日志字段、卡契约全部保留。navv19 只改两件事：

1. **IDGATE 的站点检查接受"原值或本次飞行自己的钩子字"**。上次没正常退出留下的我们的 B.W
   不再把下一次插卡拒掉（旧行为：`verdict=REFUSE refuse=idgate why=0x00000035`，用户被迫拔电池）；
   站点是我们的字时走 install() 的三态收养（`cleaned=1`），释放时仍恢复原厂值（`rel=0`）。
   野值仍然 REFUSE，一个字节都不写。
2. **提交证据和最终汇总不再依赖 Fn2**：`p0_commit()/p9_commit()` 无论成功失败，返回前都写一次
   `p0_evt_save()/p9_evt_save()`；成功 toast 是 `Wrote OK`；每 200 帧自动把 `NOVAHOLD.LOG`
   的汇总节重写成 `when=final`。

`REAL=0` 仍与 navv18 逐字节等价（`test_navv19_equiv.py` 75 checks）；navv18 的 4 套套件用
**未修改的原文件**跑在 navv19 BIN 上全部通过（84 + 392 + 117 + 75 = 668 条断言）。

---

## 1. 两处改动（以及"为什么不用再拔电池"）

### 1.1 上次没正常退出 → 下次插卡被拒

真机日志：`verdict=REFUSE refuse=idgate why=0x00000035`（`IDG_WHY_SITE`）。

根因不是站点坏了，而是**站点上是上一次飞行自己的 B.W**：`0x0480A442` 原本 `404a70b5`，
上次飞行写了我们的 B.W 后断电；navv18 的 `idgate_check()` 检查 4 只接受原值，于是在
`install()` 的三态逻辑（`site == patch` 本来就能收养）之前就拒绝了。

navv19：

- `idgate_check(want_swap, want_mute2, want_uirecv, swap_patch, mute2_patch, uirecv_patch)`：
  检查 4/5/6 各接受 `{原值, 本飞行要写的 patch 字}`；patch 字由 `nav_swap_patch()` /
  `mute_key2_patch()` / `ui_recv_patch()` 用与安装器相同的编码器算出，传 0 时只认原值（fail-closed）。
- `install()` 的收养路径原样保留：`site == patch` → `st.patched = patch`；stub 仍是我们的时候
  `cleaned=1`；释放 `restore_site(st.patched)` 只在站点仍是我们自己的字时写回原厂值。
- MUTE2 的收养路径顺手修了一个旧 bug：navv18 把"读到的站点字"存进 `g.orig`，导致收养后释放
  变成 no-op、钩子留在站点上；navv19 用 `g.sitew` 记读到的字、`g.orig` 恒为分析原值。
- UIRECV 增加同样的收养：站点是我们自己的 BL 时重写 relay/站点，释放恢复原厂 BL。

**不拔电池的边界（重要）**：这只覆盖"上次留下的是我们自己的钩子字，且 stub/桩区仍是我们的"。
如果留下的是野值、或 stub 被清掉导致站点指向不可执行字节，navv19 仍然 REFUSE。这是故意的
fail-closed，不是"任何崩溃都能自愈"。

### 1.2 没按 Fn2 就关机 → 汇总和写日志丢了

真机证据：`NOVAHOLD.LOG` 只有 `when=install`（`frames=3 held_ms=68`），没有 `when=final`；
`NAVW10.LOG` 里一条 `p0wr` 都没有。

navv19 三件：

1. `p0_commit()` / `p9_commit()` 改成单出口包装：body 跑完（成功、白名单拒绝、侧写回滚、
   range/gate、UI 任务超时）**返回前恰好调用一次** `p?evt_save()`。该调用在
   `p?_commit_core()` 之外，所以 UI 任务里的 job 仍然零文件 IO。
2. 成功 toast `Wrote OK`；失败保留 `Not applied` 以及按原因的分类提示。
3. `hook_swap()` 每 200 个被抑制的 exchange（`LOG_PERIOD_FRAMES`，纯帧计数，不读事件环）
   调用 `log_emit(2)` 重写 `NOVAHOLD.LOG`，`when=final`。它**不设置** `logged_final`，
   所以真正按 Fn2 时仍会写一条更新的 final。

---

## 2. 与 navv18 的关系

```
navv18（只读输入）                          navv19（本目录）
├─ 菜单/页模型/LUT/语言包/白名单/REAL=0   →  逐字节相同
├─ idgate.c / idgate.h                    →  检查 4/5/6 接受原值或本飞行的钩子字
├─ navanav.c                              →  gate_eval 传入三个钩子字；log_emit(2) 周期汇总；
│                                            "Wrote OK" toast；收养后 st.logper 计时
├─ page0_live.c / page9_live.c            →  p?_commit 单出口、每次返回都落盘；core 零写入
├─ mute_key2.c/.h                         →  mute_key2_patch()；accept 自己的 B.W；修复收养释放
├─ ui_queue.c/.h                          →  ui_recv_patch()；accept 自己的 BL；release 恢复原值
├─ check_navv19.py                        →  navv18 的 84 条 + 44 条 navv19 静态检查（共 128）
├─ navv19_harness.py                      →  navv18 的机器（未改行为）
├─ test_navv19_fixes.py                   →  新增：两处修复的行为/静态证明（209 assertions）
├─ test_navv19_whitelist.py               →  navv18 白名单套件（392 assertions）
├─ test_navv19_evidence.py                →  13 条白名单行重跑真 dispatcher（117）
└─ test_navv19_equiv.py                   →  REAL=0 vs navv18（75 checks）
```

- navv18 及以下、`repo/`、`_todo.json`、`CURRENT.md`、其他卡包均未改动；`verify_all.sh` 未改。
- 9 个已发布 BIN（novahold ×3、novanav ×2、navv2..navv10）+ navv11..navv18 的 sha256
  在 `build_navv19.sh` 构建前后各校验一次；navv18 的 sealed/raw BIN 也单独钉了 sha。
- 语言包：`out/NOVALANG_NAVV19.BIN` = `out/NOVALANG_NAVV18.BIN`（75,008 B，
  `7a5365dd…fc1f`）。navv19 新增的界面文字只有英文源串，不改语言包。

---

## 3. 产物与卡

| 产物 | 说明 |
|---|---|
| `out/GX9LDR_NAVV19.BIN` | 封尾版（raw 243,640 B + 40 B GX9S），entry 0x00A13008 |
| `out/NOVALANG_NAVV19.BIN` | navv18 语言包逐字节副本 |
| `port/gx9/navv19/out/` | 中间件、disasm/nm/size、构建信息 |
| 桌面 `GX9卡-navv19-写-最小` | `REAL=1 P9REAL=0 LUTHOOK=0 MUTEKEY=0` + OSDOFF=1/UIQ=0/SAFE=1/IDGATE=1 |
| 桌面 `GX9卡-navv19-零写` | `REAL=0`（只读；日志同样会周期写 final） |

两张卡都带全 6 个键位（`KEY_UP=0x08 KEY_PREV=0x40 KEY_DOWN=0x10 KEY_NEXT=0x20 KEY_SET=0x1000
KEY_BACK=0x480`），并过 `port/gx9/check_card_cfg.py`（exit 0）。

---

## 4. 复算

```sh
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/navv19/build_navv19.sh            # 编译 + 128 静态 + 209 + 392 + 117 + 75 + navv18 原套件 + 卡

# 单独跑：
python port/gx9/navv19/check_navv19.py --elf port/gx9/navv19/out/navv19.elf \
  --bin port/gx9/navv19/out/navv19.bin --sealed port/gx9/navv19/out/navv19.sealed.bin \
  --nm port/gx9/navv19/out/navanav.nm.txt                          # 128 checks
python port/gx9/navv19/test_navv19_fixes.py \
  --bin port/gx9/navv19/out/navv19.sealed.bin --nm port/gx9/navv19/out/navanav.nm.txt  # 209
python port/gx9/navv19/test_navv19_whitelist.py \
  --bin port/gx9/navv19/out/navv19.sealed.bin                      # 392
python port/gx9/navv19/test_navv19_evidence.py                     # 117
python port/gx9/navv19/test_navv19_equiv.py \
  --bin port/gx9/navv19/out/navv19.sealed.bin --parent out/GX9LDR_NAVV18.BIN  # 75
```

---

## 5. 未证 / 边界（明说）

- **真机未跑**：两处修复的证据来自真固件字节 + unicorn + 源码断言；真机"连续换卡/断电重插"
  尚未实测。`cleaned=1`、`when=final`、`Wrote OK` 都是可 grep 的现场证据，请以真机日志为准。
- **收养只认本镜像自己的钩子字**：镜像大小/布局变化会改变 B.W，旧卡留下的字可能不再匹配；
  这是故意的 fail-closed。
- **周期汇总的开销未测**：每 200 帧写 4 KB，慢卡上可能有轻微卡顿；真机未测。
- 白名单的边界（13 行、一行一个值、ABORT 不入表、eep 何时进非易失存储）与 navv18 报告相同，
  本版没有外推。
