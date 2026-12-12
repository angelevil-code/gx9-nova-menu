# navv33 — navv32（多 LUT 槽位）+ navv31（Fn2 修复）的**合并**

> 2026-12-12 · 交付目录 `port/gx9/navv33/` · 发布物 `out/GX9LDR_NAVV33.BIN`（271 920 B）
> 基线：**`port/gx9/navv32` 整目录复制**（只把 `out/` 清掉），然后把 **navv31 对 `navanav.c` 的
> 改动逐处移植进来**。navv31 / navv32 / navv2..navv28 **一个字节都不写**：构建对两棵兄弟树、
> 两个已发布 BIN、整棵受保护树做前后 sha256 校验（§7）。
> **真机未跑**：全部结论来自 unicorn（A 级，离线）与静态层（A 级）。未证项见 §8 与
> `reports/navv33-2026-12-12.md` §6。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 这一版做什么？ | 把两条并行分支合成一条：**navv32 的多 LUT 槽位**（`LUTSLOT`/`LUTNAME0..7`、菜单 `LUT slot` 行、内容哈希签名、缺文件回落）**＋ navv31 的 Fn2 修复**（按下沿+位判定、像素体检只记录不服从、`a:\NAVAWAY.LOG` 信标、`AWAYBOTH`/`AWAYDB`/`AWAYLOG`、长按 `Restored: OK`），一张卡同时具备。 |
| 基线是什么？ | `navv32` 的**整目录副本**。相对 navv32 **只有 `navanav.c` 一个文件变了**：navv31 的补丁共 19 段，其中 16 段直接落、**1 段是真冲突**（`v21_looks_sync`，手工合并）、2 段是文本相邻（CFG 解析链插入点、装机 arm 后的 `v21_looks_sync()` 调用，去重）。LUT 模块 `lut_hook.c/.h`、页面模型 `nav_pages_v8.c/.h`、两个强度模块、中继 **逐字节仍是 navv32 的**。 |
| 合并的冲突在哪？ | 只有**一处**是真冲突：`v21_looks_sync()` —— navv32 让 0/1 行只在“槽卡”上跟随引擎菜单状态；navv31 让它**无条件**跟随 section（否则改强度会把 LUT 关掉）。合并后：**只有载荷自己可能写过 section 时才读 section**（槽卡，或 AWAY 装机 arm 成功），第 3 行（`LUT slot`）仍是 navv32 的。其余两处是文本相邻（CFG 解析链的插入点、装机 arm 后的那次 `v21_looks_sync()` 调用），已去重。 |
| `AWAY=0` 还是 navv32 吗？ | **是，逐字节**（帧/整空间 store 审计/日志/固件补丁字/两个 LUT section/卡文件/I-O 计数）。`test_navv33_equiv.py` 与**已发布 navv32 BIN** 对跑 21 个场景 **265 条断言**。 |
| `AWAY=1`（不设 `LUTSLOT`）还是 navv31 吗？ | **是，逐字节**（同上，另加信标首词 `NAVV31→NAVV33` 掩码）。`test_navv33_vs31.py` 与**已发布 navv31 BIN** 对跑 15 个场景 **188 条断言**。 |
| 两个特性同时在吗？ | 是。`test_navv33_combo.py` 81 条：`AWAY=1 + LUTSLOT=1` 开机用槽 1 → 点 Fn2 进菜单（直接停在 `LUT slot`）→ 切到槽 2 → 退出直通后 section 是槽 2 的表 → 长按 2 秒走唯一释放路径。 |
| 断言多少条？ | 本版自有 **1 274 条**（静态 263 / 等价-32 265 / 等价-31 188 / AWAY 145 / 槽位 332 / 组合 81）+ 桌面卡 41 = **1 315**；其中**完全新写 797 条**，另 477 条是两边套件在本 BIN 上的重跑。父套件（navv19..navv26，20 个套件、未改一文件）**2 608 条 / 0 失败**。 |
| 上机一句话？ | 插 `GX9卡-LUT总卡`：开机取景**反相**（slot 0）；**点一下** Fn2 → 菜单停在 `LUT slot` → 切 slot 1/2 → 画面立刻变；再点一下回取景；**按住 2 秒** → `Restored: OK`。`a:\NAVAWAY.LOG` 有最后一行状态，`a:\NOVAHOLD.LOG` 有 `lutslot=`/`awaytap=`。 |

---

## 1. 两个分支，一条卡

```
navv28 ──┬── navv31  只改 navanav.c：Fn2 失效的四个根因（按下沿 / 位判定 / 像素只记录 / 信标）
         └── navv32  改 5 个文件：LUTSLOT + LUTNAME0..7 + 菜单 "LUT slot" + 内容哈希 serial + 回落
                    ↓
              navv33 = navv32 的整棵树 + navv31 的 navanav.c 改动（逐处移植）
```

navv31 的四个根因（`reports/navv31-2026-12-12.md` §2）与本版对应：

| 缺陷 | navv31 的修法 | navv33 里在哪 |
|---|---|---|
| **D1** 安装期像素体检一票否决点按 | `st.away_pix = front_looks_like_pixels(...)`，**只记录**，照画；`AWAYBOTH=1` 两块扫描缓冲都画 | `away_try_menu()`（与 navv31 相同） |
| **D2** 动作绑在“松开”采样 | **按下沿 + 位判定**：`on = (kw & st.away_key) != 0`；`0→1` 是 TAP，`1→0` 只重新武装；长按用电平 `away_hold && now-press_t >= 2000` | `away_key_act()`（与 navv31 相同） |
| **D3** 直通失败不可见 | 直通每 200 次交换重写摘要（`AWAYLOG=1`）+ 看门狗写 `a:\NAVAWAY.LOG` | 直通分支 + `nova_wd_tick()` + `away_beacon_write()` |
| 附带 | Looks 0/1 行跟随 section（改强度不再关掉 LUT） | `v21_looks_sync()` —— **与 navv32 的槽行合并**（§3） |
| 附带 | 长按退出显示 `Restored: OK`（navv22 语义） | `away_take_for_exit()` / `away_notice_both()` |

navv32 的槽位（`reports/navv32-*.md`、`port/gx9/navv32/README.md`）原样保留：8 个槽、8.3 名字
校验、`parse_card_at()` **唯一一次** `p_file_read`、缺文件回落 `NOVALUT.BIN`、槽模式 serial =
**CRC-32(2916 节点字节)**、`lut3d_slot_set()` **不写 section**（写入仍只走
`lut3d_menu_apply()`）。

---

## 2. 这次合并到底改了哪几处

`diff port/gx9/navv32/navanav.c port/gx9/navv33/navanav.c` 的全部内容（数值以实际文件为准）：

| # | 位置 | 来源 | 说明 |
|---|---|---|---|
| 1 | 头部注释 + `AWAY_ACT_*` + 四个 `AWAY_*` 常量 | navv31 | `AWAY_ACT_MENU_ON/OFF` → `AWAY_ACT_TAP/EXIT`；`AWAY_DB_MAX`/`AWAY_MENU_MS`/`AWAY_BCN_PATH`/`AWAY_BCN_LEN` |
| 2 | `hstate` 的 AWAY 字段 | navv31 | 去掉 `away_idle/away_held/away_want_n`，加 `away_raw/cnt/lvl/arm/press_t/fn2ms/tap/seen/pix/db/bcn/both` |
| 3 | `cfg_t` 尾部 | navv31 | `awaydb/awayboth/awaylog`（navv32 的 `lutslot/lutslot_set/lutname_set/lutname[8][12]` 在 `lutstr` 后面，不动） |
| 4 | **`v21_looks_sync()`** | **两边的冲突点** | 见 §3 |
| 5 | `away_pass_state()` | navv31 | 追加 `&& !st.released` |
| 6 | `away_key_act()` / `away_try_menu()` / `away_take_for_exit()` / `away_notice_both()` | navv31 | 按下沿、位判定、去抖、电平长按、只记录、两块缓冲、退出前取屏 |
| 7 | `nova_wd_tick()` + `away_beacon_write()` | navv31 | 信标只由看门狗任务写；**navv33 额外**在 `lut3d_slot_cfg()` 时追加 `lutslot=/lutfile=/lutfallback=`（放在 `state=` 之后、计数器之前，长飞行也不怕被截断），并保证缓冲区写满时**最后一行仍有换行** |
| 8 | 直通分支 / 菜单分支 | navv31 | `AWAY_ACT_TAP` 切换、`AWAY_ACT_EXIT` → `nova_exit_service()`、直通里每 200 帧 `log_periodic()` |
| 9 | `log_emit()` | 两边 | navv31 的 `awaytap/awayseen/awayfn2/awaypix/awaydb/awayboth/awaylog` + navv32 的 `lutslot/lutfile/lutfallback`（后者仍只在 `lut3d_slot_cfg()` 时打印） |
| 10 | CFG 默认值 / 解析链 / 装机 seed | 两边 | 三个 `AWAY*` 键插在 `LUTSLOT/LUTNAME` 之后、`AWAYKEY` 之前（`key_match` 是前缀测试，顺序不能乱）；`key_setup()` 里 seed 检测器 |
| 11 | 装机 arm 后的 `v21_looks_sync()` | **两边的文本相邻** | navv31 在 arm 后调用、navv32 在 `lut3d_slot_cfg()` 时调用 → 合并成**一次** `if (st.away_lut) v21_looks_sync();`（`v21_looks_sync()` 内部自己决定读不读 section） |

**没有改的**：`away_toggle_mask()`（0x80 的推导）、MENU 分支那行掩码、navv26 的菜单键解码、
`lut_hook.c/.h`、`nav_pages_v8.c/.h`、两个 LUT 模块与中继、`AWAY=0` 的整条路径、释放路径
（`nova_release_run()` 仍然只有一个实现）。

---

## 3. Looks 页的 4 行：两个特性在这里正面相遇（本题的“必然冲突”）

navv32 的 Looks 页是 4 行：

| 行 | 内容 | 谁拥有 |
|---|---|---|
| 0 | `LUT On/Off` | navv13（真功能） |
| 1 | `LUT select`（Identity / Card file） | navv13 |
| 2 | `LUT strength`（0..4） | navv21 |
| 3 | **`LUT slot`（Slot 0..7）** | **navv32** |

navv31 的修正是：“0/1 行必须跟随 **section 的真实状态**”。原因：AWAY 卡在装机时直接
`lut3d_menu_apply(1,1)` 写 section，**不经过页面模型**，于是页面显示 `OFF / Identity`，而
section 是 `flags=0x07 / mode=7` —— 操作员**一改强度**，confirm 就送 `(0,0)`，把 LUT 关掉。
navv32 只在**槽卡**上同步 0/1 行（`lut3d_menu_state()`），所以非槽卡的 AWAY 卡仍有这个 bug。

合并后的规则（`navanav.c` 的 `v21_looks_sync()`）：

```c
if (lut3d_slot_cfg()) {                 /* navv32：槽卡读引擎菜单状态 */
    lut3d_menu_state(&lon, &lsel);
    ui_value_set(0, lon); ui_value_set(1, lsel);
    own = 1;
}
if (cfg.away && st.away_lut) own = 1;   /* navv31：AWAY 装机 arm 成功的卡，读 section */
if (own) {
    mode = lut3d_section_mode(1u);      /* 7 = 我们的卡表（On+Card）；0 = 关 */
    if (mode == 7) { row0 = 1; row1 = 1; }
    else if (mode == 0) { row0 = 0; }
}
ui_value_set(2, lut3d_strength());
ui_value_set(3, lut3d_slot());          /* navv32 的槽行，原样保留 */
```

三点设计意图：

1. **两个能力都在**：槽卡照旧（0/1 行显示引擎真实 On/Card、第 3 行显示当前槽、切槽立即生效）；
   AWAY 卡照 navv31（0/1 行跟随 section，改强度不再关掉 LUT）。
2. **`AWAY=0` 逐字节等于 navv32**：非槽卡的 `AWAY=0` 飞行 `own` 恒为 0，不读 section、不碰 0/1 行，
   页面与 navv32 完全一致 —— navv31 的无条件版本会去读**相机自己的** section 状态，那会破坏等价性。
   这是本次唯一一处**有意偏离 navv31**，由“`AWAY=0` 必须与 navv32 逐字节等价”这条硬要求决定，
   在 README 和报告里都写明。
3. **槽行不被破坏**：`ui_value_set(3, ...)` 只在页进入/翻页时同步，行 3 的 confirm 仍是
   `v32_looks_slot()`（`lut3d_slot_set()` → `lut3d_menu_apply()`，唯一 apply 路径）；改强度/切槽
   都不会把 LUT 开或关。

验收证据（都在套件里）：

- `test_navv33_equiv.py` S7p / S7sp / N5：`AWAY=0 + PAGE=6`（Looks 页**在装机时就是活的**）
  与 navv32 逐字节相同 —— 覆盖了“页面真的在屏幕上”这条路径，而不只是“函数没被调用”。
- `test_navv33_away.py` A18：AWAY 卡在菜单里把强度 4→3，section 仍然 `flags=0x07 mode=7`。
- `test_navv33_combo.py` C1/C2/C3：同一个飞行里行 3 = 1（槽）、行 0/1 = (1,1)（section）、
  切到槽 2 后行 0/1 仍是 (1,1)、再改强度仍是 `flags=0x07`。
- `check_navv33.py` L 段：源码层的门（`if (own)` 只出现一次、`mode == 7u` 只出现一次、
  装机只有一次 `v21_looks_sync()` 调用、`if (lut3d_slot_cfg()) v21_looks_sync();` 已不存在）。

---

## 4. CFG：两边的键全在，默认值互不干扰

| 键 | 来自 | 默认 | 说明 |
|---|---|---|---|
| `LUTSLOT` | navv32 | 0（不写 = 不进入槽模式） | 0..7，这次开机打开哪个槽 |
| `LUTNAME0..7` | navv32 | 不写 | 给槽改名（8.3，写 `a:\NOVAHOLD.CFG`） |
| `AWAYDB` | navv31 | **0** | 按下沿去抖的“额外一致采样数”；0 = 第一个采样就算 |
| `AWAYBOTH` | navv31 | **1** | 点按进菜单时两块扫描缓冲都画 |
| `AWAYLOG` | navv31 | **1** | 直通摘要 + `a:\NAVAWAY.LOG` 信标 |
| `AWAY/AWAYKEY/AWAYDOT` | navv28 | 0 | 语义不变 |

解析链顺序是**前缀敏感**的（`key_match()` 是前缀测试）：`LUTSLOT/LUTNAME` → `AWAYDB/AWAYBOTH/AWAYLOG`
→ `AWAYKEY` → `AWAY`。`check_navv33.py` M 段与 `check_cfg_navv33.py` 都断言了这个顺序与范围。

`AWAY=0` 时三个新键**一个分支都不进**（与 navv28/navv31/navv32 同一条纪律），等价套件逐字节证明。

---

## 5. 验证（本目录的套件）

| 套件 | 条数 | 断言什么 |
|---|---|---|
| `check_navv33.py` | **263** | 产物（sealed/entry/RAM）；**只有 1 个文件变了**；释放路径唯一；两边的 CFG 键与顺序；注入顺序；LUT 文件逐字节 = navv32；槽结构；日志门；Looks 4 行；**K 段**：按下沿/位判定/电平长按/像素只记录/两缓冲/信标/`released=off`；**L 段**：合并边界（`if (own)` 唯一、装机只有一次 sync、AWAY 日志块在 `if (cfg.away)` 里）；**M 段**：两边能力都在 |
| `test_navv33_equiv.py` | **265** | `AWAY=0` vs **已发布 navv32 BIN**，21 个场景逐字节（帧/整空间 store 审计/日志/补丁字/section/卡文件/I-O 计数）；另有 X1/X1b（无槽词、无 AWAY 词）、X2（键数）、X3（真实 apply 站点） |
| `test_navv33_vs31.py` | **188** | `AWAY=1` 且不写槽键 vs **已发布 navv31 BIN**，15 个场景逐字节（含两次点按、三个新键、长按、信标、真实 apply 站点）；X2/X2b/X2c 键数 |
| `test_navv33_away.py` | **145** | navv31 的 AWAY 契约在本 BIN 上：一次按下即出菜单、像素体检不再吞点按、AF/AE 不误触、`AWAYDB`、`AWAYBOTH`、`AWAYLOG`、信标、长按 `Restored: OK`、Exit NOVA、强度可编辑且不关 LUT |
| `test_navv33_slots.py` | **332** | navv32 的槽契约在本 BIN 上：8 槽/8 文件、内容哈希签名、损坏回落、`LUTNAME`、菜单即时切换、`LUTSTR` 组合、释放幂等 |
| `test_navv33_combo.py` | **81** | **组合**：`AWAY=1+LUTSLOT=1` 开机槽 1 → 点 Fn2 → 切槽 2 → 退出后 section 是槽 2 → 长按释放；缺文件回落；不写槽键 = navv31 的卡；释放路径幂等 |
| `mk_cards_navv33.py` | 41 | 桌面卡在 unicorn 里整卡跑一遍（三槽、内容哈希、一次按下出菜单、槽切换、信标、长按退出） |
| `run_parents.sh` | **2 608** | navv19..navv26 的 **20 个父套件**原文件未改跑在本 BIN 上（0 失败；navv23 的输出格式是 `388 assertions, 0 failed`，其余是 `SUMMARY`） |

**刻意不跑的**：`navv28/test_navv28_away.py`（A6/A6b/A7/A14 断的是 navv28 的“松开才动作”语义，
navv31 有意改掉）与 `navv28/test_navv28_equiv.py`（被本目录两个等价套件取代，父本分别是
navv32 BIN 与 navv31 BIN）。理由写在 `run_parents.sh` 头部，不是漏跑。

---

## 6. 桌面卡 `GX9卡-LUT总卡`

```
GX9LDR.BIN   271 920 B   navv33 sealed（raw 271 880 + 40 B GX9S trailer）
NOVAHOLD.CFG      475 B   AWAY=1 LUTHOOK=1 LUTSTR=4 LUTSLOT=0 AWAYBOTH=1 AWAYLOG=1 PAGE=6 SEL=3
NOVALUT.BIN     2 948 B  slot 0  反相表（Y'=63-Y）        content=0x…
NOVALU0.BIN     2 948 B  slot 1  恒等表（什么都不改）      content=0x…
NOVALU1.BIN     2 948 B  slot 2  暖色表（Cr+8 Cb-6 Y+2）  content=0x…
NOVALANG.BIN   75 008 B  navv19 的语言包
怎么做.txt
```

开机 slot 0（反相）；**点一下 Fn2**（按下就切）→ 菜单直接停在 Looks 的 `LUT slot` 行；
SET/UP/DOWN/SET 在 0/1/2 之间切换、**立即生效**；再点一下回取景；**按住 2 秒** → `Restored: OK`。
卡上的三个文件按内容哈希区分，切槽后 `lutslot=/lutfile=` 立刻变化，`a:\NAVAWAY.LOG` 末行同时
带着 `lutslot=/lutfile=`。把 `NOVALU0.BIN` 删掉再选 slot 1 就是“回落”演示：画面回 slot 0 的表、
日志 `lutfallback=1`、屏幕 `Missing slot: NOVALUT`、不崩。

---

## 7. 构建与硬约束

```sh
sh port/gx9/navv33/build_navv33.sh            # 发布构建：6 个自有套件 + 20 个父套件（2 608 条）
PARENTS=0 sh port/gx9/navv33/build_navv33.sh  # 迭代构建（跳过 2000+ 父断言）
```

构建对以下内容做**前后 sha256 校验**，任何变化都拒绝发布：

- `port/gx9/navv2 .. navv28`、**`navv31`、`navv32`**、`novahold`、`novanav`、`hookdraw`、`repo/`
  的整棵源树（`find -printf '%p %s %T@'` 清单）；
- 32 个已发布 BIN **加上 `out/GX9LDR_NAVV31.BIN` 与 `out/GX9LDR_NAVV32.BIN`**（本版的两个合并源）；
- `port/gx9/check_card_cfg.py`、`verify_all.sh`（不是本版的东西）；
- `PARENT31_SHA=eb515cc6…`、`PARENT32_SHA=237f6682…`：两个合并源必须正是任务里说的那两个 BIN。

`CURRENT.md` / `_todo.json` 属于长任务台账，别的 agent 会写，本构建**只报告不校验**。

---

## 8. 边界与未证（真机才能回答）

- **真机未跑**。所有结论是 unicorn 里两个真 BIN 的逐字节对照 + 源码静态层。
- 未证：**取景里切槽后“立即看见”**（离线只能证 section 与 relay 的表换了）；
  **固件是否因签名变化而重传**（与本项目 navv13 的 signature 机制同一个假设，
  见 `reports/lut-audit-2026-12-09.md`）；**FN2 一次 100 ms 点按能否被至少采到一次**
  （看 `a:\NAVAWAY.LOG` 的 `keyreads`/`seen`）；**看门狗写信标对相机的影响**；
  **`AWAYDB=0` 在真机键字抖动下会不会多计 tap**（多了就改 `AWAYDB=1`）。
- 槽号**不持久化**：重启回到 CFG 的 `LUTSLOT`（强度 `LUTSTR` 仍持久化，与 navv21 一致）。
- `LUTNAME` 必须是 8.3；非法名被忽略（槽用默认名）。
- 本版**有意**让 `AWAY=0` 的非槽卡不读 section（与 navv31 的无条件版本不同，见 §3 第 2 点）。
