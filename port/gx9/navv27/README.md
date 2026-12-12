# navv26 — 一张卡 + CFG 开关：把 navv19/20/21/22/23/25 合进一个载荷

> 2026-12-11/12 · 交付目录 `port/gx9/navv26/` · 发布物 `out/GX9LDR_NAVV26.BIN`
> 基线：**navv25**（`out/GX9LDR_NAVV25.BIN`，sha256 `037e03e3…fd93def`）复制而来；
> 并入 **navv22** 的退出机制与 **navv20/21** 的 LUT 双站点与强度；navv23 的护栏与 navv25 的
> PS 探针原样保留；navv19 的白名单/日志加固/站点收养原样保留。
> **navv19..navv25 一个字节都没有改**（构建对 `port/gx9/navv2..navv25`、`novahold`、`novanav`、
> `hookdraw`、`repo/` 做前后 manifest 校验，对 29 个已发布 BIN 做前后 sha256 校验）。
> 真机未跑：全部结论来自真固件字节 + 真 dispatcher（`0x04270042`）+ unicorn；未证项见 §10。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 为什么合并？ | 用户现在按功能换 5 张卡。正确形态是**一张卡 + CFG 开关**：新功能默认关闭，要用哪个就把那个键写成 1。 |
| 合了什么？ | navv19（白名单写/日志加固/站点收养）+ navv20（LUT 双路径分流）+ navv21（LUT 强度）+ navv22（退出/回标准状态）+ navv23（提交护栏）+ navv25（PS 派生表探针）→ 一个 BIN。 |
| 全关和 navv19 等价吗？ | **逐字节等价**（帧 / 日志 / 站点字 / store audit / 卡文件），9 个场景 + 字面全关键位卡；`test_navv26_equiv.py` **112 条**。 |
| 每个功能单开还是原来的行为吗？ | 是。`test_navv26_features.py` **90 条** + 六个父载荷自己的套件**原文件、未改一行**跑在本 BIN 上：navv19 209/392/117/75、navv20 157/73、navv21 129/44/78/84/68、navv22 150、navv23 388/86、navv25 144/117。 |
| 三个组合开关？ | `SUBMIT_GUARD=1+REAL=1`、`LUTHOOK=1+LUTSTR=2`、`PSTYLE_PROBE=1+SUBMIT_GUARD=1` 各跑一遍，外加「全开 + Exit NOVA」整卡场景：`test_navv26_combo.py` **42 条**。 |
| 释放路径只有一份吗？ | 只有 `nova_release_run()/nova_release_finish()` 一份，四个触发点全走它；它把 LUT 两站点/OSD/UI/键发布器/站点/段字全部还原并回读。`test_navv26_release.py` **53 条**。 |
| 有没有合不进去的模块？ | **没有**。六项全部并入，且全关等价成立。唯一的"取舍"见 §9：`LUTSTR` 从 navv21 的 `a:\NOVAUI.CFG` 升格为卡上 CFG 键（默认 0=恒等），`EXITWATCH` 拼在卡上会多一个 `wd=` 字段。 |
| 构建时断言总数？ | 新增 **460** 条 + 继承 **2311** 条 = **2771** 条，全部 PASS。 |
| 上机一句话？ | 全关卡：日志与 navv19 逐字节相同；主卡：`verdict=HOOKED`、`guard=1 win=1`、无 `lutprobe=`/`psprobe=`/`exit=` 字段；退出用菜单最后一行 `Exit NOVA`，看到 `Restored: OK` 即回到标准状态。 |

---

## 1. 一张卡 + CFG 开关（**用法表**，先看这张）

卡上只有 `a:\NOVAHOLD.CFG` 一个开关文件。**每项功能默认都是"不启用"**；改一行就换功能，
不用换卡、不用换 BIN。

| CFG 键 | 默认 | 打开 | 说明 / 证据 |
|---|---|---|---|
| `REAL` | `1` | `1` | navv19 产品默认：真写相机设置（页 0/9 的二级提交）。`0` = 只读飞行（逐字节 == navv19 的 REAL=0） |
| `IDGATE` | `1` | `1` | 装钩前核对固件身份与站点字；野值一个字节都不写 |
| `SAFE` | `1` | `1` | 卡上存在 `a:\GX9SAFE.TXT` 时拒绝飞行 |
| `LUTHOOK` | `0` | `1` | **navv20/21**：3D LUT 引擎。两个 apply 分支（`0x0403F31E` 的 `bl`、`0x0403F7B6` 的 `b.w`）都装到同一个 8 B 跳板，relay 按 LR 分流 |
| `LUTPROBE` | `0` | `1` | **navv20**：只观察。装同一个钩子，relay 一个 section 字节都不写，只记录两条路径的 LR |
| `LUTSTR` | `0` | `0..4` | **navv21**：强度档。`0` = 恒等表（= 不加 LUT）、`1..3` = 25/50/75% 混合表、`4` = 卡表原样（= navv20 的默认）。**默认 0 就是不启用** |
| `SUBMIT_GUARD` | `0` | `1` | **navv23**：每次提交读-改-写 + 掩码 diff + 超范围当场回滚 + 再快照确认 |
| `GUARD_WIN` | `1` | `1` | 护栏审计 `0x06137C90+0x4740`（含 664 B 镜像）；`0` = 任务注释里的字面写法（可复现反例） |
| `GUARD_MEASURE` | `0` | `1` | 逐行测量 41 行（**会真的改设置**，实验台专用；没有 `SUBMIT_GUARD` 时强制关掉） |
| `PSTYLE_PROBE` | `0` | `1` | **navv25**：用 `PSTYLE_ITEM` 做两次受护栏空提交，请固件重算 PS/派生菜单表；写 `a:\NAVPS.LOG` |
| `PSTYLE_ITEM` | `0x001F` | `0x001F` | 探针提交的 item（`0x0032` 是负对照：门禁拒绝） |
| `PSTYLE_VALUE` | `0x0000` | `0/1/2` | 探针提交的 value |
| `EXITWATCH` | `1` | `1` | **navv22**：拔卡自卸载看门狗（默认开）。`0` 只是回归开关：不建任务、日志 `wd=0` |
| `UNINSTALL` | `0` | `1` | **navv22**：插卡只还原、不装钩、不画一帧、不接管屏幕（卸载卡） |

> 拼写规律：**卡上不写这个键 = 用默认值**。`LUTSTR` 只有 `LUTHOOK=1`/`LUTPROBE=1` 的飞行才起作用；
> 两者都为 0 时连 `a:\NOVAUI.CFG` 都不会被打开（`test_navv26_equiv.py` E12 计数证明）。

### 1.1 怎么"换功能"

```
全关（== navv19）              REAL=0 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 PSTYLE_PROBE=0 UNINSTALL=0
主卡（写 + 护栏）              REAL=1 SUBMIT_GUARD=1 LUTHOOK=0        ← 桌面 GX9卡-navv26-总卡
只试 LUT 引擎                  LUTHOOK=1 LUTSTR=4（+ 卡上放 a:\NOVALUT.BIN）
只观察 LUT 两条路径            LUTPROBE=1 LUTHOOK=0
测某一行是否安全               SUBMIT_GUARD=1 GUARD_MEASURE=1 REAL=1（实验台专用）
探针一次 Photo Style 派生表    SUBMIT_GUARD=1 PSTYLE_PROBE=1 REAL=1
退出/交还相机                  菜单最后一行 Exit NOVA（SET）/ 拔卡 / BACK+AFAE 2 秒 / Fn2
```

---

## 2. 合并来源与"改了哪个文件"

以 **navv25** 为基线复制，再用三方合并（base = navv19）把 navv21、navv22 的改动并进来。合并后：

| 文件 | 来源 | 说明 |
|---|---|---|
| `submit_guard.c/.h`、`page0_live.c/.h`、`page9_live.c/.h` | **navv25 逐字节** | 护栏 + 第 4 审计区 + PS 探针，一行没动 |
| `lut3d_lite.c/.h`、`lut9.c/.h`、`lut_str.c/.h`、`lut_cfg.c/.h`、`lut_relay.S`、`nav_pages_v8.c/.h` | **navv21 逐字节** | 双站点 relay（零栈）+ 上游 `lutc.c` 算术 + 5 档强度 + Looks 第 3 行 |
| `mute_key.c/.h`、`mute_key2.c/.h`、`osd_off.c/.h`、`ui_queue.c/.h`、`pages_v11.c/.h` | **navv22 逐字节** | 退出机制的四个站点模块 + 「Exit NOVA」行 |
| 白名单/IDGATE/EEP 审计/存储/页模型/桩/链接脚本… | **navv19 逐字节** | 见 `check_navv26.py` B 组（逐文件 sha 比对） |
| `navanav.c` | **三方合并** | CFG 表 + 启动顺序 + 释放路径 + 日志字段 |
| `lut_hook.c/.h` | **三方合并** | navv21 的双站点/强度 + navv22 的 `lut3d_section_mode()/lut3d_orig_mode()/lut3d_hook_restore_leftover()` |
| `ui.c` | **三方合并** | navv22 的退出提示帧 + navv23 的 `ui_toast_get` 导出 |

**只有 4 个文件需要真合并**（`navanav.c`、`lut_hook.c`、`lut_hook.h`、`ui.c`），其余 62 个文件
merge 后与来源逐字节相同——这一条由 `check_navv26.py` B 组逐文件核验（含行尾归一：
本树 CRLF/LF 混用，合并改写了这 3 个文件的行尾）。

### 2.1 合并时遇到的唯一真冲突

`navv20` 把安装条件从 `if (cfg.luthook)` 改成 `if (cfg.luthook || cfg.lutprobe)`（只观察卡也要装钩），
`navv22` 在同一行加了 `st.lutinst = lut3d_hook_active()`（释放报告要跟踪站点）。合并结果（两者都保留）：

```c
if (cfg.luthook || cfg.lutprobe) {
    lut3d_relay_config(cfg.luthook, cfg.lutprobe);
    (void)lut3d_hook_install();
    st.lutinst = lut3d_hook_active() ? 1u : 0u;    /* 只有真装上时才纳入释放报告 */
}
```

另外 `navv22` 的 `lut3d_orig_mode()` 用的是 navv19 的 `g_ready`，navv21 已把它改名 `g_lut3d_ready`：
合并时改这一行（`lut_hook.c`），行为不变。

---

## 3. 释放路径：**只有一份**（navv22）

```
                ┌────────────────────────── 四个触发点 ──────────────────────────┐
   Fn2(BACK)    │  菜单 Exit NOVA(SET)   拔卡(看门狗×2 次失败)   BACK+AFAE ≥2 s │
   预算/首帧超时 │  安装失败回退                                                  │
                └───────────────────────────────┬──────────────────────────────┘
                                                ↓  st.exit_req → nova_exit_service()
                                   nova_release_run(reason, notice, hold)
                                                ↓
        ① mute_release()  ② osd_off_disarm(1)  ③ lut3d_hook_release()（两个站点 + 段字）
        ④ ui_release()    ⑤ rep_refresh()/rep_score()（回读每个站点 + OSD 平面位 + LUT mode）
        ⑥ notice_paint()（纯 RAM 提示帧）  ⑦ 保持 EXIT_HOLD_MS=2000 ms  ⑧ nova_release_finish()
                                                ↓
                              restore_site(st.patched)  ← 漏斗（"接管"本身）最后还原
                                                ↓
                        st.done=1 / st.released=1（之后任何键都不再装钩）
```

* **单一实现**：`check_navv26.py` C 组与 `test_navv26_release.py` R1 逐条计数——
  `lut3d_hook_release()` 1 处、`osd_off_disarm()` 1 处、`ui_release()` 1 处、`mute_release()` 1 处、
  `nova_release_finish()` 内的 `restore_site()` 1 处。navv19 原有的 4 处安装失败回退
  `restore_site()` 保留不动（总数为 navv19+1）。
* **释放路径不写卡**：静态断言释放函数体内没有 `p_fopen`/`p_file*`/`nova_card_present`。
* **回读判据**：`restore=ok` 只在回读值等于 want 时为真；日志逐站点 `site=<addr>:<want>/<got>`，
  另有 `osd=<got>/<want>`、`lutrb=<got>/<want>`、`rbad=`、`rsite=`。
* **LUT 段字也还原**：`lut3d_hook_release()` 会把两个已知 section 的 flags/value/mode/签名写回
  进 `lut3d_init()` 抓到的原值（LUTHOOK 装过钩的飞行）。
* **LUT 两个站点都还原**（`0x0403F31E` 的 BL 与 `0x0403F7B6` 的 B.W）；日志报告沿用 navv22 的
  格式，只登记站点 A + 段 mode，站点 B 由 `test_navv26_release.py` R2 每次触发后直接读回断言。
* **探针/护栏状态**：`PSTYLE_PROBE` 的第 4 区（`0x05EB0000+0x9800`）**不参与回滚**
  （它是探针的测量对象），但释放后 `ps_*` 状态不再变化、护栏三区仍可回读；R3 证明
  第二次 `nova_release_run()` 一个字节都不写、日志不变。

---

## 4. 开机顺序（要求 3）

```
entry()
 ├ 0) payload_verify() 自检（sealed 才跑，失败直接 return，不写一个字节）
 ├ 1) init_mem() / ui_init() / cfg_load()            ← 先读卡上 CFG
 ├ 2) if (UNINSTALL) nova_uninstall(); return         ← 卸载卡：装钩之前返回
 ├ 3) SAFE → IDGATE（gate_eval()）                    ← 纯读门禁，拒绝就 log_entry 后返回
 ├ 4) LUT 表准备：lut3d_init()（+ 卡上 LUTSTR 覆盖）   ← 只读/只建表，不写固件
 ├ 5) REAL / L1A2STEP / 白名单严格 / guard latch / 第 4 区 latch / P9/P23 latch
 ├ 6) key_setup() / nav_store_load_v4() / PAGE= / SEL=
 ├ 7) dly_tsk(SETTLE) / 读 surface 记录                ← 到这里还没写一个固件字节
 ├ 8) install(): 漏斗（接管）→ 槽/桩（复用或新建）→ UIHOOK → OSDOFF → MUTEKEY → **LUT 双站点**
 ├ 9) 交换服务：nova_exit_service()、日志、PS 探针/测量轮触发
```

> `FUSE`（navv15/16 的崩溃熔断）在 navv17 已**停用**，键仍被解析但只打印 `fuse=retired`、
> 不碰任何文件，因此没有 "RAMFUSE" 需要并入；`SAFE`/`IDGATE` 是两个纯读门禁，默认开。

`check_navv26.py` E 组静态断言这条链的**顺序**（8 个地标 + `install()` 内"漏斗最先、子功能在后"），
`test_navv26_features.py` V8 用 store 审计**运行期**证明：SAFE/IDGATE 拒绝时连一个站点字都没改；
不拒绝时第一条固件 store 就是漏斗。

---

## 5. RAM：各模块静态缓冲与 `.bss` 预算（要求 4）

预算来自链接脚本：`port/gx9/nova_payload_gx9.ld` 的 `ASSERT(_end <= 0x00B33000)`
（memplan `slot_end`，之后是 journal/stub/scratch）与 `.data <= 8 KiB`。

| 指标 | navv25 | navv26 | 差 |
|---|---:|---:|---:|
| `.text` | 250,644 | 260,532 | **+9,888** |
| `.data` | 6,168 | 6,272 | **+104** |
| `.bss` | 426,597 | 442,409 | **+15,812** |
| `_end` | `0x00ABB510` | `0x00AC19EC` | +25,820 B |
| 距 `slot_end 0x00B33000` 余量 | 490,224 B | **464,404 B** | 仍 > 450 KiB |

`.bss` 按目标文件（= 模块）分摊（`check_navv26.py` F 组每次构建重算并断言总和）：

| 模块 | `.bss` | 主要静态缓冲 |
|---|---:|---|
| `navanav.o` | 149,012 | `band_buf` 138,240（NOVA 唯一的 band 缓冲，8 带）+ `log_emit.log` 4,096 + `wd_stack` 4,096（看门狗任务栈）+ `cfgbuf` 512 |
| `i18n_pack_v8.o` | 131,275 | 语言包（navv19 原样） |
| `submit_guard.o` | 110,293 | `sg_a`/`sg_b`/`sg_mbase` 各 19,908（三区快照 ×3）+ `sg_menu` 38,912（第 4 区）+ `sg_mlog` 9,000 |
| `lut_hook.o` | 14,061 | `g_lut3d_pack` 5,832（恒等 + 卡表）+ `g_lut3d_card_pack` 2,916（纯卡表）+ `g_file` 2,948（`a:\NOVALUT.BIN`）+ `g_id_lut` 2,187 |
| `page0_live.o` | 9,248 | `p0_hex` 7,168 + `p0_ev` 1,408（护栏/事件明细环） |
| `ui.o` | 7,517 | `ui_choices` 4,096 + `ui_items`/`ui_val_other` 各 1,664 |
| `page9_live.o` | 6,920 | `p9_hex` 4,928 + `p9_ev` 1,408 |
| `lut_str.o` | 4,374 | `g_mix_lut` 2,187 + `g_card_lut` 2,187（混合用中间表） |
| `eep_audit.o` | 3,377 | 侧写审计 |
| `lut_cfg.o` | 3,088 | `g_rd`/`g_wr`/`g_rb` 各 1,024（`a:\NOVAUI.CFG` 读改写） |
| `nav_store_v4.o` | 2,078 | 持久设置 |
| 其余 11 个目标文件 | 8,704 | 合计 |
| **合计** | **442,327**（+89 B COMMON/尾填充 = 442,416） | |

**结论**：合并后 `.bss` 增加 15.8 KiB，`_end` 仍低于 `slot_end` 464 KiB，**预算内**。
新增的大块只有 navv21 的两张 729 节点表（+4.3 KiB）与 navv20 的纯卡表/文件缓冲（+5.9 KiB），
其余都是既有模块的既有缓冲（navv25 就有的护栏快照与第 4 区）。

---

## 6. 验证（断言数与口径）

新增套件（本目录）：

| 套件 | 断言 | 证明什么 |
|---|---:|---|
| `check_navv26.py` | **163** | 产物/seal；**合并映射**（62 个文件逐字节等于来源）；单实现计数；14 个 CFG 开关的解析与默认值；开机顺序；`.bss` 预算与逐模块表；LUT 模块无固件字面量、relay 与 navv20 逐字节相同 |
| `test_navv26_equiv.py` | **112** | **全关 == navv19 逐字节**：9 个场景（探针/按键/Fn2/相机页/REAL=1 提交/预算到期/SAFE 拒绝/IDGATE 拒绝/安装拒绝）×（帧、日志、站点字、store audit、卡文件）+ 字面全关键位卡 + `EXITWATCH=1` 拼写卡 + 不打开新卡文件 + 无新日志字段 |
| `test_navv26_features.py` | **90** | 每个开关单开的行为：双站点装钩与跳板解码、relay 真的按 LR 分流（写/复位）、只观察卡一个字节都不写、强度 0/2/4 三锚点与"卡上 LUTSTR 覆盖 NOVAUI.CFG"、看门狗默认/关闭/拒绝、卸载卡、护栏 census、PS 探针、**开机顺序的运行期证据** |
| `test_navv26_combo.py` | **42** | 三组指定组合 + 「全开 + Exit NOVA」整卡场景（站点/OSD/LUT 段字全部还原） |
| `test_navv26_release.py` | **53** | 单一释放路径（静态计数）+ 四个触发点的运行期回读 + 幂等 + 释放后不再装钩 |
| `check_cfg_navv26.py` | 35/卡 | 本载荷自己的卡检查器（**没有动共享 `check_card_cfg.py`**）：六个键位、未知键报错、取值范围、`--profile main|off` |
| **新增合计** | **460** | |

继承套件（父载荷的**未修改原文件**，跑在本 BIN 上，`sh run_parents.sh`）：

| 套件 | 断言 | 来源 |
|---|---:|---|
| `test_navv19_fixes` / `whitelist` / `evidence` / `equiv` | 209 / 392 / 117 / 75 | navv19 |
| `test_navv20_lutlr` / `probe` | 157 / 73 | navv20 |
| `test_navv21_lut9` / `str` / `cfg` / `strength` / `menu` | 129 / 44 / 78 / 84 / 68 | navv21 |
| `test_navv22_exit` | 150 | navv22 |
| `test_navv23_guard` / `equiv` | 388 / 86 | navv23 |
| `test_navv25_probe` / `equiv` | 144 / 117 | navv25 |
| **继承合计** | **2311** | |

**总计 2771 条断言，全部 PASS。**

> 父套件为什么需要一个 runner：navv22 的看门狗在 `entry()` 里调 `acre_tsk`（`0x03FC2820`），
> 父载荷的 unicorn 机都没有这个内核入口。`run_inherited.py` 在**共享基类**
> `test_novahold_unicorn.Machine` 上补这一个回答（返回假 task id、记录 `T_CTSK`），
> 父套件文件本身一行未改。

关键复算数字：

* 全关飞行与 navv19：帧 3,686,400 B 逐字节相同；日志 masking 掉每镜像自己的 `gxld=` 后逐字节相同；
  7 个补丁字（漏斗/槽/MUTE2/UI/OSDOFF/LUT/loader）相同；store audit 相同；卡文件集与内容相同。
* `EXITWATCH=1` 拼写时只多一个 `wd=1`（navv19 没有 → 只差这一个 token + `cfg=` 计数）；
  `acre_tsk` 恰好 1 次（navv19 0 次），**0 条固件 store**。
* `LUTSTR` 三锚点：`0` == `g_lut3d_pack[0]`（恒等表）逐字节；`4` == 卡表逐字节；
  `2` ≠ 两者；卡上 `LUTSTR=1` 覆盖 `a:\NOVAUI.CFG` 的 `LUTSTR=3`。
* relay 分流：`LR=0x0403F322` → 写 section（`flags=0x07 mode=7`、2916 节点 == `g_lut3d_pack[1]`）；
  `LR=0x0403E07A` → 复位 flags/value/mode 0/0/0 且 `apfix+1`，不碰 `sec+0x000`。
* PS 探针（真 dispatcher）：`pscase=2 psapply=2 psflag=0->1 psrej=0000 psreg1=127 psreg2=0
  win=eep=ctr=x664=0 psok=1 pstyle=ok`。

---

## 7. 产物与卡

| 产物 | 说明 |
|---|---|
| `out/GX9LDR_NAVV26.BIN` | 封尾版（raw 266,804 B + 40 B GX9S = 266,844 B），entry `0x00A13008`，sha256 `3c1df6ae…537f2` |
| `out/NOVALANG_NAVV26.BIN` | navv19 语言包逐字节副本（75,008 B，`7a5365dd…fc1f`；navv26 不新增界面串） |
| 桌面 `GX9卡-navv26-总卡` | `REAL=1 SUBMIT_GUARD=1 LUTHOOK=0`，其余 navv26 键全默认（`LUTPROBE=0 LUTSTR=0 PSTYLE_PROBE=0 UNINSTALL=0 GUARD_WIN=1 GUARD_MEASURE=0`；`EXITWATCH` **不拼写** = 默认 1 = 看门狗开）+ navv23/25 的写配置（`P9REAL=1 OSDOFF=1 MUTEKEY=0 UIHOOK=0 UIQ=0 WHITELIST_STRICT=0 SAFE=1 IDGATE=1`） |
| 桌面 `GX9卡-navv26-全关` | 任务的全关清单：`REAL=0 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 PSTYLE_PROBE=0 UNINSTALL=0 GUARD_MEASURE=0`；`SAFE=1 IDGATE=1` 保持 navv19 的产品默认（"全关"指新开关全关，不是关掉两个只读门禁），`EXITWATCH` 同样不拼写 |

两张卡都带六个键位、8.3 文件名、无子目录、CFG ≤ 512 B，过 `check_cfg_navv26.py`
（`--profile main|off`，exit 0），并在 unicorn 里启动验证：总卡 `verdict=HOOKED guard=1 win=1`、
无 `lutprobe=`/`psprobe=`/`exit=`/`wd=` 字段；全关卡与 navv19 逐字节相等（`mk_cards_navv26.py`
每次构建重跑这个对照：日志/帧/站点字/store 审计/卡文件，只 mask 每镜像自己的 `gxld=` 与
"本版本认得的键数" `cfg=`）。

---

## 8. 复算

```sh
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/navv26/build_navv26.sh          # 编译 + 460 新断言 + 2311 继承断言 + 两张卡

# 单独跑：
python port/gx9/navv26/check_navv26.py                      # 163 静态
python port/gx9/navv26/test_navv26_equiv.py \
  --bin port/gx9/navv26/out/navv26.sealed.bin --parent out/GX9LDR_NAVV19.BIN      # 112
python port/gx9/navv26/test_navv26_features.py \
  --bin port/gx9/navv26/out/navv26.sealed.bin --nm port/gx9/navv26/out/navanav.nm.txt  # 90
python port/gx9/navv26/test_navv26_combo.py  ...            # 42
python port/gx9/navv26/test_navv26_release.py ...           # 53
sh port/gx9/navv26/run_parents.sh                           # 2311（父套件原文件）
python port/gx9/navv26/check_cfg_navv26.py <CFG> --profile main
python port/gx9/navv26/mk_cards_navv26.py --force
```

依赖：Python 3 + `capstone` + `unicorn` + `tools/env.sh` 的 llvm-mingw。

---

## 9. 取舍与已知差异（明说）

1. **`LUTSTR` 从卡上的 `a:\NOVAUI.CFG` 升格为 `NOVAHOLD.CFG` 键**（默认 `0` = 恒等，不启用）。
   navv21 的语义保留：卡上不写 `LUTSTR` 时仍读 `a:\NOVAUI.CFG`，默认 `4`（= navv20 行为），
   所以"只开 `LUTHOOK=1`"的卡与 navv20 逐字节写出同一张表；卡上写了 `LUTSTR` 时以卡为准。
   这样"一张卡 + CFG 开关"才成立（用户不必为了强度去编辑第二个文件）。
2. **拼写 `EXITWATCH` 会多一个 `wd=` 日志字段**（navv22 原设计）。因此"与 navv19 逐字节等价"的
   最强口径是**不拼写 `EXITWATCH`**（默认 1，看门狗照样跑，但日志不新增 token）；
   拼写时必须 mask `wd=` 与 `cfg=`，`test_navv26_equiv.py` E11 就是这么做的，并把差异**断言**出来，
   而不是悄悄藏掉。
3. **`cfg=` 计数差异不可消除**：navv26 比 navv19 多认 6 个键（`LUTSTR SUBMIT_GUARD GUARD_WIN
   GUARD_MEASURE PSTYLE_PROBE PSTYLE_ITEM PSTYLE_VALUE UNINSTALL` 里 navv19 不认识的 8 个）。
   任何"新增 CFG 键"的版本都有这一条（navv20..navv25 同样）。全关套件因此分成两半：
   **不拼新键的 9 个场景是"零 mask 全等"**，拼了字面全关键位的卡只差 `cfg=`（E10 断言差 8 个键）。
4. **第 4 审计区不参与回滚**（navv25 设计）：它是 PS 探针的测量对象，回滚等于擦掉测量结果。
   释放路径不动它；`PSTYLE_PROBE=0` 时它根本不启用。
5. **`MUTEKEY=1` 的站点与 `MUTEKEY=2` 不同**：合并后仍按 `cfg.mutekey` 三态选择，navv22 的
   `mute_release()` 原样保留。释放报告只在装过的那一个站点上 `rep_add`。
6. **没有合不进去的模块**。唯一"不能保持全关等价"的假想是把 `EXITWATCH=1` 当成默认日志字段
   （那会让所有卡都多 `wd=`），所以它保持"拼了才打印"。

---

## 10. 未证 / 边界（明说）

* **真机未跑**。全部结果来自真固件字节 + 真 dispatcher（`0x04270042`）+ unicorn。
  真机上没测过的：LUT 双站点同时装钩的稳定性、`EXIT_HOLD_MS=2000` 的提示帧在真机上的观感、
  `acre_tsk` 在本载荷调用上下文里是否成功（失败时 `wd=0`，菜单/硬退/Fn2 仍有效）、
  五档强度在同一台相机上的画面差、`PSTYLE_PROBE` 两次提交的耗时。
* **全关等价是"我们的机器"上的逐字节**：帧、日志、站点字、store 审计、卡文件。真机上
  "逐字节"只能靠日志与屏幕判据（`gxld=` 是每镜像自己的字长，必然不同）。
* **强度混合表是上游算术 + navv13 的打包**，字节可比对；"50% 看起来像不是一半的 look" 是人的判断，未做。
* **释放的 LUT 段还原**只覆盖 `lut3d_init()` 抓到的两个已知 slot（kind 0/1 的 idx 0）；
  其它 slot 的派生状态不在审计内。
* **回滚/还原都是 RAM 写回**，不撤销固件已经排队的 EEPROM 写。
* **`GUARD_MEASURE=1` 会真的改设置**（41 行各提交一次再恢复），只在实验台用。
* 父载荷的 `check_navv2x.py` 静态检查器**没有**跑在本 BIN 上：它们断言的是各自版本的
  单站点/键集等性质，与本合并版冲突（例如 navv19 的"LUT 只有一个站点"）。行为面由父套件覆盖，
  静态面由 `check_navv26.py` 覆盖。
