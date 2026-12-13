# 开机守卫 "误判 4 站点" —— 根因审计与修法

> 2026-12-13 夜 · 产物 `private/guard-misjudge/` · **只读分析**（没有碰相机、没有改 `repo/`、
> `port/gx9/navv50/`、`_todo.json`、`CURRENT.md`、任何卡包）。
> 结论分三档：**[O] 直接观测/可复算**、**[D] 机械推导**、**[未证] 必须上机**。
>
> **目录说明**：同目录的 `FINDING-1.md` / `RETRACT-1.md` 是 lead 的两份自查记录
> （"OSD 常量与固件不符" → 十分钟后撤回）。本文 §1 独立复核了 7/7 常量与 1.51、1.54 都一致，
> 结论与 `RETRACT-1.md` 相同；`FINDING-1.md` 的表格不要再引用。`RETRACT-1.md` 提出的
> "一次上电多次 entry" 假设，本文 §4.5 给出可核验的判据（`t_entry`）与修法（§6-D5）。
---

## 0. 五句话结论（先看这里）

1. **1.54 与 1.51 在 7 个守卫站点上逐字节相同。** 相机上的 1.54 明文
   （`out/gx9_pkg/plain_step2b/`，对应 `step2b_real_loader.bin`，报告明确写它是"机上 1.54"）
   与官方 1.51 明文只差 **189 B / 4 段**：loader stub、loader_status、版本字、卡挂载钩子。
   **7 个站点一个字节都没动**，7 个 `guard_orig()` 常量在两版都对得上。[O]

2. **`stale=4` 不是"常量与固件不符"。** 同一台相机、同一个固件，日志里的 `stale` 取值是
   **0 / 2 / 4 都有**（下表 13 趟）。常量不符会让 `stale` **恒定 ≥4**，不可能有的趟是 0。
   ⇒ 那 4 个词是**上一趟飞行自己留下的补丁**，守卫把它们恢复成原厂字是**正确行为**。[O]

3. **"拔电池后 RAM 干净、`stale=4` 还在"这条前提，现有两份日志都不支持。**
   `boot#5`/`boot#6` 的日志里同时有 `fuse_kept1`/`fuse_kept2`（熔断记录在 RAM `0x00B2F000`，
   没有 flash 段会碰它）和 `cleaned=1`（跳板槽 0x03E9F098 还占着，而 flash 镜像里那里是 0xFF）。
   **这两个字段任何一个成立，都说明这一趟的 DRAM 没有被清过**——所以它们不是拔电池冷启动。[O]

4. **设计缺陷是真的，但不是这次日志的原因。** `guard_class()` 的"落点在窗口里就算我们的"这条判据
   **没有任何证明义务**：它把"是不是我们写的"换成了"看起来像不像往我们的窗口跳"。同时它用
   **编译期常量** `guard_orig()` 当恢复值。只要固件在站点处与我们的分析不同（换版本、官方 1.54、
   以后升级），它就会把别的版本的字节写进正在运行的固件。**这条必须改**，但要改对：[O]/[D]

5. **改法：写入前日志（write-ahead journal） + 只认精确字 + 删掉窗口写回 + 加重入闩。**
   即"只恢复到我们上次**亲手读到并记下的**原字，绝不用编译期常量；没有记录就一个字节都不写"。
   这正好是你倾向的方向，但**不能只做"永不写回"**——那会把 2026-12-13 10:15 那个复位循环放回来。
   §6 给了代价、伪代码和验证方法。[D]

---

## 1. 七个站点逐站对账

地址映射：`服务地址 = 链接地址 | 0x80000000`。段基址
`program = 0x03E80000`、`postboot1 = 0x047F0000`（`port/gx9/navv50/sites.h`、`srv_ram.py` 一致）。

| # | 站点 | 链接地址 | 服务地址 | 段+偏移 | 1.51 实际字 | 1.54 实际字 | `guard_orig()` | `guard_patch()` | 补丁形态/落点 |
|---|---|---|---|---|---|---|---|---|---|
| 0 | FUNNEL | `0x0480A442` | `0x8480A442` | postboot1 + `0x1A442` | `B5704A40` | `B5704A40` | `B5704A40` | `9E29F694` | B.W → `0x03E9F098` |
| 1 | OSD_APPLIER | `0x0407F9AA` | `0x8407F9AA` | program + `0x1FF9AA` | `B0CEB510` | `B0CEB510` | `B0CEB510` | `BB8DF61F` | B.W → `0x03E9F0C8` |
| 2 | MUTE_SITE | `0x041B4EE4` | `0x841B4EE4` | program + `0x334EE4` | `B085B530` | `B085B530` | `B085B530` | `47702001` | `movs r0,#1; bx lr`（非分支） |
| 3 | MUTE2_SITE | `0x041B5C2C` | `0x841B5C2C` | program + `0x335C2C` | `FA90F7FF` | `FA90F7FF` | `FA90F7FF` | `BA5AF4E9` | B.W → `0x03E9F0E4` |
| 4 | LUT_SITE | `0x0403F31E` | `0x8403F31E` | program + `0x1BF31E` | `FB37F7FF` | `FB37F7FF` | `FB37F7FF` | `FEE5F65F` | BL → `0x03E9F0EC` |
| 5 | LUT_SITE2 | `0x0403F7B6` | `0x8403F7B6` | program + `0x1BF7B6` | `B8EBF7FF` | `B8EBF7FF` | `B8EBF7FF` | `BC99F65F` | B.W → `0x03E9F0EC` |
| 6 | UI_RECV_SITE | `0x03F6D5B4` | `0x83F6D5B4` | program + `0xED5B4` | `FC2FF2AD` | `FC2FF2AD` | `FC2FF2AD` | `F534F3EA` | BL → `0x04758020` |

**窗口判据 `guard_window()`（`navanav.c:1431-1436`）**：

```
[0x03E9F098, 0x03E9F100)   104 B   loader stub 之后的 0xFF 填充（1.51/1.54 都是 FF）
[0x04758020, 0x0475802C)    12 B   program 里的全 FF 填充（1.51/1.54 都是 FF）
```

**这 7 个固件字本身往哪里跳**（`dec_bw`/`dec_bl` 逐字解出来）：

| 站点 | 固件字 | 解码结果 | 落在窗口？ |
|---|---|---|---|
| FUNNEL / OSD / MUTE | `B5704A40` / `B0CEB510` / `B085B530` | 不是分支（push/sub） | 否 |
| MUTE2_SITE | `FA90F7FF` | BL → `0x041B5150` | 否 |
| LUT_SITE | `FB37F7FF` | BL → `0x0403E990` | 否 |
| LUT_SITE2 | `B8EBF7FF` | B.W → `0x0403E990` | 否 |
| UI_RECV | `FC2FF2AD` | BL → `0x0421AE16` | 否 |

⇒ **7/7：固件字 = `guard_orig()`；7/7：固件字不落在任何窗口里。**
⇒ 冷启动（flash 重新装载）时 `guard_class()` 对 7 个站点必然全部返回 `CLEAN`，`stale` 必为 0。

复算命令：`python private/guard-misjudge/scripts/analyze_sites.py --verify-constants`
（19 个宏从 6 个源文件重新读出并与模型比对，输出见 `out/analyze_sites.txt`）。

---

## 2. "1.51 vs 1.54" 差异表

两份明文：`out/gx9_dec/03_program.bin`（官方 1.51，sha256 `72f1c906…c65c`）与
`out/gx9_pkg/plain_step2b/03_program.bin`（机上 1.54，sha256 `1d9a2d77…5e8b`）。
`05_postboot1.bin` 两份**完全相同**（sha256 `d1e333a7…99ee`）。

| # | 运行时地址 | 长度 | 1.51 | 1.54 | 是什么 | 碰到 7 站点？ |
|---|---|---|---|---|---|---|
| 1 | `0x03E9F000` | 152 B | 全 `FF` | loader stub 代码 | 1.54 的 loader stub（288 B 文件里的代码部分） | 否 |
| 2 | `0x03E9F100` | 32 B | 全 `FF` | 全 `00` | `loader_status` 初值 | 否 |
| 3 | `0x03F60002` | 1 B | `51` | `54` | 版本字 1.51 → 1.54 | 否 |
| 4 | `0x0407D030` | 4 B | `fff75dfc`（`bl 0x0407C8EE`） | `21f6e6ff`（`bl 0x03E9F000`） | 卡挂载钩子 | 否 |

- 总差异 **189 B / 4 段**，**没有一段落在 7 个站点上**。
- `STUB_SLOT`（`0x03E9F098..0x03E9F0FF`）在**两版里都是 104 B `FF`**——1.54 的 stub 只写到 `0x03E9F097`
  就停了。这正是守卫选它当跳板槽的依据，1.54 没有破坏这个前提。[O]

**所以"1.54 在这些位置本来就与 1.51 不同"这个前提，对我们手上这台相机的固件不成立。**
如果相机现在跑的**不是**我们这份 1.54（例如后来被官方包升过级、或刷过别的构建），§7 的真机只读
一次就能判定——那也是唯一权威的判定方式。

---

## 3. `guard_class()` 逐站点模拟

`navanav.c:1459-1471` 的判据原文等价于：

```
if (cur == orig)                -> CLEAN          不写
if (patch && cur == patch)      -> OURS(exact)    写回 orig
t = dec_bw(cur, site);  if (t in window) -> OURS(window)   写回 orig   ← 危险的一条
t = dec_bl(cur, site);  if (t in window) -> OURS(window)   写回 orig   ← 危险的一条
otherwise                       -> REFUSE         整趟拒绝，零写
```

对 7 个站点分别喂 6 种 `cur` 的完整表格见 `out/analyze_sites.txt` §3；摘要：

| `cur` 是什么 | 判定 | 会不会写 |
|---|---|---|
| 1.51 固件字 | **7/7 CLEAN** | 不写 |
| 1.54 固件字（= 1.51） | **7/7 CLEAN** | 不写 |
| 本镜像的精确补丁字 | **7/7 OURS(exact)** | 写回 1.51 原厂字（正确） |
| 旧版 navv 的补丁字（落点 `STUB_SLOT+8` 等） | **7/7 OURS(window)** | 写回 1.51 原厂字（本意如此） |
| 任何一个"往窗口跳"的外来 B.W/BL | **7/7 OURS(window)** | **写回 1.51 原厂字（错！）** |
| 其它任何值（含 `0x00000000`） | **7/7 REFUSE** | 整趟零写 |

**误判链（假设 1.54 在某站点确实与 1.51 不同）**——以 OSD 为例：

```
1.54 在 0x0407F9AA 的真实字 = X ≠ B0CEB510
  → guard_class 第一、二条都不中
  → 若 X 恰好解码为 B.W/BL 且落点 ∈ {0x03E9F098..0x03E9F100, 0x04758020..0x0475802C}
  → 返回 OURS(window)
  → guard_put() 写入 0xB0CEB510（1.51 的 `push {r4,lr}; sub sp,#0x38`）
  → 若真实函数的序言是 `push {r4,r5,lr}`（或别的栈帧），后续 pop/局部变量全错
  → UI/按键/快门声/模式异常，且 install() 之后 idgate 只看"是否等于我们的 orig"，
    于是它永远发现不了这件事
```

**这条链的每一步我都复算过**（`analyze_sites.py` §3 的 "foreign B.W into window" 行），
唯一没证的是第一步："1.54 的真实字 X 到底是不是 B .W/BL 且落进窗口"。
**而 §2 已经证明：对机上这份 1.54，X 就是 1.51 的字，不是分支。** 所以现在这条链**没有入口**。

### 3.1 全镜像扫描：固件里到底有没有"往窗口跳"的字？

对官方 1.51 的 `program`（9,895,936 B）+ `postboot1`（4,456,448 B）共 **3,588,096 个 32 位字**
逐字跑守卫自己的 `dec_bw`/`dec_bl`，落点命中两个窗口的：

```
dec_bw() -> 窗口：0 个
dec_bl() -> 窗口：0 个
```

⇒ 在这份固件里，**任何"往我们窗口跳"的分支都只可能是我们写的**。这既解释了守卫当初为什么敢
用这条判据，也说明它的危险只在"固件与我们分析的镜像不同"时才出现——正是版本漂移这一类。[O]

---

## 4. 那 4 个站点是哪 4 个？

### 4.1 直接回答

**最可能：`0 FUNNEL` + `1 OSD_APPLIER` + `4 LUT_SITE` + `5 LUT_SITE2`。**
依据是"这张卡一趟最多只能写这 4 个站点"，而日志里 `stale=4` 正好是 4：

| 站点 | 何时被写 | 这张卡（`AWAY=1 LUTHOOK=1 OSDMENU=1 OSDOFF=0 MUTEKEY=0 UIHOOK=0`）会写吗 |
|---|---|---|
| FUNNEL | 每次 install，**总是** | **会**（`sitew=0xB5704A40` 是 install 时的值，说明它之前被换过） |
| OSD_APPLIER | `OSDOFF=1`，或 `OSDMENU=1` 时 install 里就补（`navanav.c:5952-5954`：`if (cfg.away && cfg.osdmenu && !st.osdoff) osd_off_install_menu()`） | **会**（`osdmenu=1` 就是"装成功了"） |
| MUTE_SITE | `MUTEKEY=1` | 不会 |
| MUTE2_SITE | `MUTEKEY=2` | 不会 |
| LUT_SITE / LUT_SITE2 | `LUTHOOK=1` | **会**（`luthook=1 lutf=2 apbl=2`） |
| UI_RECV | `UIHOOK=1` | 不会 |

所以这张卡一趟 install 恰好写 **4 个站点：FUNNEL + OSD_APPLIER + LUT_SITE + LUT_SITE2**。
`stale=4` = 这 4 个全在，一个不多一个不少——**数量本身就把集合钉死了**。
**这是推导，不是日志直读**：`nova_boot_guard()` 只记数量，不记是哪几个（见 §5.3）。

> 一个理论上的保留：更老的测试卡（`MUTEKEY=1`/`UIHOOK=1`）留下的 MUTE/UI 残留也会占格子。
> 但本构建这一趟自己就写满 4 格，**最简解释仍然是这 4 个**；而且无论哪 4 个，都改变不了"数量随
> 上一趟变化、固件字异常给不出这种变化"的结论。

> 数量对不上的两种情况都见过，也能解释：`navv62` 的 `stale=2` 是上一趟退出/崩溃前**已经释放了两个**
> （只剩 LUT A/B），`navv60` 的 `stale=4` 和 navv50 一样是四个全留。**关键点不是"总是 4"，而是
> "4 是这个构建能写出的最大值，而 0/2/4 会随上一趟的收尾状态变化"**——固件字异常给不出这种变化（§4.3）。

### 4.2 为什么不能从日志直接读出这 4 个

`guard=1 stale=N` 只累加计数（`navanav.c:1524`），没有站点位图。只有 `guard=2` 拒绝时才打
`gsite=/gsitew=`（第一个外人站点）。所以"哪 4 个"只能从**配置 × 代码**反推，或者下一次改成打位图（§5.3）。

### 4.3 反证：不是 4 个固件字

必须同时解释"同一固件为什么有的趟 stale=0/2"：

| 日志 | boot# | t_entry | guard | **stale** | cleaned | fuse_kept | t_install_ms |
|---|---|---|---|---|---|---|---|
| navv50-film | 1 | 656 | 0 | **0** | 0 | 0 | 3750 |
| navv51-film | 1 | 616 | 0 | **0** | 0 | 2 | 3720 |
| navv51-osdoff | 1 | 681 | 0 | **0** | 0 | 4 | 3766 |
| navv52-film | 1 | 597 | 0 | **0** | 0 | 5 | 3806 |
| navv60-triple | 1 | 748 | 0 | **0** | 0 | 0 | 3858 |
| navv60-triple-1 | 2 | 612 | 0 | **0** | 0 | 0 | 3835 |
| navv61-NOVAHOL3 | 4 | 732 | 0 | **0** | 0 | 0 | 3957 |
| navv61-NOVAHOLD | 5 | 918 | 0 | **0** | 0 | 1 | 4127 |
| navv62-NOVAHOLD | 1 | 699 | 0 | **0** | 0 | 0 | 3918 |
| **navv62-NOVAHOL1** | 2 | 687 | 1 | **2** | 1 | 1 | 3909 |
| **navv60-osdmen0** | 3 | 716 | 1 | **4** | 1 | 1 | 3935 |
| **navv50-clean-NOVAHOLD** | 5 | 631 | 1 | **4** | 1 | 1 | 3742 |
| **navv50-clean-NOVAHOL1** | 6 | 647 | 1 | **4** | 1 | 2 | 3764 |

（`python private/guard-misjudge/scripts/audit_logs.py`，原始输出 `out/audit_logs.txt`。）

**同一台相机、同一个 1.54 固件、同一个构建**（`gxld=0x00045FD8` 的 navv50 既出现 `stale=0` 也出现 `stale=4`；`gxld=0x000461AC` 的 navv60 同样）。
如果 4 个站点处的固件字与 `guard_orig()` 不符，那么：
- 它们要么被判 `OURS`（`stale` 恒 ≥4，**与 9 趟 stale=0 矛盾**）；
- 要么被判 `REFUSE`（`guard=2`，日志里从来没有过）。

⇒ 唯一自洽的解释：**`stale` 的数量 = 上一趟飞行在复位前还留着的补丁数**（0/2/4 随上一趟退出/崩溃的
时点变化）。守卫的分类是对的，恢复的也是对的。

### 4.4 两条 `stale=4` 日志是热启动的硬证据

- `fuse_kept1/2`：熔断记录在 **RAM `0x00B2F000`**（`fuse.h`，在 program 段之外、loader 1 MiB 读窗口之外），
  没有任何 flash 段会重写它。读到它 ⇒ DRAM 从上一次开机活到了这一次。
- `cleaned=1`：`navanav.c:4044-4049` 的置位条件是"`STUB_SLOT[0] != 0xFF`，且窗口内容
  `slot_is_our_stub()` 认得"。flash 镜像里 `0x03E9F098` 是 `FF`（§2），所以**如果这一趟是冷启动
  （flash 重新装载），这里必然是 `FF`，`cleaned` 必然是 0**。它是 1 ⇒ 跳板槽里还留着上一趟的跳板。

⇒ `boot#5/#6` 这两趟**不可能是"拔电池 3 分钟之后"的冷启动**。如果用户确实在某个 boot# 上拔过电池，
那份日志不在这两份里（`NOVAHOL2/3` 槽可能被轮转覆盖了）。

### 4.5 顺带："一次上电多次 entry" 假设的核验

你的新假设（第二次 entry 看见自己第一次写的补丁 → `stale=4`）**在代码上成立**，但**不能解释这两份日志**：

| 事实 | 依据 |
|---|---|
| `boot#N` = 卡上 `a:\NOVABOOT.DAT` 计数 +1，**每次 entry 加一**（不是每次上电加一） | `navanav.c:4237-4256`，`log_path_select()` 在 `entry()` 里 |
| `t_entry` = entry 走到 config 阶段时的 `sys_ticks()`（**开机毫秒**，紧接 `cfg_load()` 之后） | `navanav.c:4243`；`plat_gx9.c:34 p_ticks()=sys_ticks()` |
| install 发生在**开机后 ≈3.7–4.1 s**（`t_install_ms` 打印的是绝对 `p_ticks()`，`navanav.c:4562,5853`） | 13 趟日志的 `t_install_ms` 都在 3720–4127 |
| 如果同一趟上电里第二次 entry 在第一次 install **之后**启动，它的 `t_entry` 必然 **≥3.7–4.1 s** | 同一线程串行：挂载工作体持锁调用 stub，entry 不返回就不会有第二次 |
| 但 13 趟日志的 `t_entry` **全部在 597–918 ms** | §4.3 表 |

⇒ 这些日志里**没有**"第一次 install 之后又 entry 一次"的痕迹。
**但重入本身是项目的已知 P1 缺口**：stub 没有"已加载"标志、载荷没有"本次上电已运行"闩，
**热插卡/重新挂载会让 `entry()` 再跑一遍**（`reports/hotinsert-verify-2026-12-12.md` §4、G3.9），
那时 `stale` 会是 **3（没进菜单）或 4（进过菜单）**，`cleaned=1`、`fuse_kept≥1`，和热启动的指纹一样，
**唯一区分是 `t_entry` 会 ≥ 第一次 install 的时刻**。修法见 §6-D。

---

## 5. 守卫的错误设计（按严重度）

### 5.1 【P0】"落点在窗口里"被当成"所有权证明"

`guard_window()` 只能回答"这个分支跳进了一块本应是我们独占的填充区"，它**不能回答"这条分支是谁写的"**。
两个窗口共 104+12=116 B，在 Thumb 下是 58 个合法分支落点；判据没有要求：
`cur` 是本版/已知版本的补丁字、跳板槽里有可用的跳板、目标恰好是跳板入口（`+0/+48/+76/+84`）。
它只要求"解出来落在这 116 B 里"。

- 在本固件上它**暂时**是对的（全镜像扫描 0 个合法分支落进窗口，§3.1）。
- 一旦站点处的固件字变化（换版本/官方更新/别的 SKU），它就可能把**固件自己的分支**认成我们的，
  然后用编译期常量把 1.51 的字写进去。**这条判据把"版本不同"直接变成了"改坏固件"。**

### 5.2 【P0】恢复值来自编译期常量，而不是"我们实际写过的字"

`guard_orig(i)` 返回 `FUNNEL_ORIG` / `OSD_APPLIER_ORIG` / ... 全是 `.h` 里的常量。
`guard_put()` 拿它去写。守卫因此**没有"我上次把哪个字节改成了什么"的记录**——
它对自己的历史只有"猜测"。只要常量和现场不一致，写回就是破坏。

### 5.3 【P1】只记数量，不记名单

`stale=4` 无法回溯是哪 4 个；`guard=2` 只记第一个外人。没有位图/字值，现场无法复核。
（这也正是这次必须靠"配置×代码"反推的原因。）

### 5.4 【P1】没有重入闩

`entry()` 每次卡挂载都会跑（stub 无 one-shot 标志）。第二次 entry 会：
`fuse_claim` 再 +1 → **守卫把正在运行的第一次飞行的 3–4 个站点恢复成原厂**（此刻固件在跑未打补丁的代码，
我们自己的钩子却在别的核上还活着）→ `init_mem()/ui_init()` 重置状态 → 再 `install()` 打回去。
中间 ~3.7 s 是"半拆半装"状态。**这是"边跑边被恢复"这个担忧的真实版本**，但它需要一次重新挂载事件，
而 §4.5 的表说明它不是这两份日志的来源。

---

## 6. 修法（按风险排序，含代价与验证）

### A. 最保守：守卫只读分类 + 拒绝飞行，永不写回

- 代码：`nova_boot_guard()` 删掉 phase 2（约 12 行），只保留分类和日志；`REFUSE` 时整趟不装。
- **代价**：把 2026-12-13 10:15 的复位循环放回来。站点残留还在 RAM 里，而跳板槽可能在冷启动/别的
  构建下变成不可用字节；固件在**载荷被调起之前**就执行那条 B .W → 跳进 0xFF → 复位 → 循环。
  守卫的 write-back 正是当时唯一能打断它的东西。恢复手段只剩"拔电池 + 取卡"。
- 验证：unicorn 上模拟"站点=我们的 B.W、跳板=FF"→ 相机停在复位循环（模型里表现为 entry 不可达）。
- **结论：可以当紧急开关，不能当长期方案。**

### B. 收紧判据：只认"精确字集合"

- `cur == 本版 patch` 或 `cur ∈ 已知旧版 patch 集合` 才算 ours；删掉窗口判据。
- **优点**：彻底关掉"固件分支被误认"的入口；旧版 patch 只要进了已知集合也能收养。
- **代价**：①旧版集合要穷举（navv41/43/44/45 的跳板偏移/literal 各不同，漏一个就把残留判成外人 →
  整趟 REFUSE → 相机要拔电池，这正是 navv19 修过的坑）；②仍然用编译期 `orig` 写回，**版本漂移的
  破坏面没有消除**，只是触发条件变窄。
- 验证：unicorn 里给 7 个站点各喂"旧版字"，断言全部 OURS；喂"固件字"断言 CLEAN；喂"外来分支"断言 REFUSE。

### C. 站点白名单：只在"邻域签名"匹配时才允许恢复

- 每个站点配 8–16 B 邻域签名（`sites.h` 已有 FUNNEL 的 12 B 唯一签名、LUT 的 `PREV/NEXT` 等），
  签名对得上才证明"这个地址上的函数还是我们分析的那个"，才允许用常量恢复。
- **优点**：比 B 强，能证明"固件没变"。
- **代价**：7 个站点都要各找到**唯一**邻域签名（部分站点目前没有现成证据，要重新逆向）；签名本身
  也会随版本漂移。
- **结论**：适合当 journal 缺失时的"第二证据"，不适合单独承担。

### D. 推荐：**写入前日志（journal）+ 精确字 + 去掉窗口写回 + 重入闩**

这正是你说的方向，我把它落成可实现的规格：

```
1) 选址：SITE_J_ADDR = 0x00B2F100（紧挨 fuse 记录 0x00B2F000；同在 payload 槽
   [0x009F0000,0x00B33000) 内、program 段 [0x03E80000,0x047F0000) 之外）。
   照 fuse.h 写三条 _Static_assert。DRAM 跨复位保留已被 fuse_kept 实测证明。

2) 记录（install 第一次写站点之前，一次写完）：
   struct { u32 magic "SVJ1", n, crc; struct { u32 site, orig, patch; } e[8]; }
   - 对每个"本趟要写"的站点：先读 cur，必须 == 编译期 orig（idgate 已经保证），
     把 **cur（真实读到的字）** 和即将写入的 patch 记进去；
   - 整条记录写一次 + dcache clean + 回读校验；失败 ⇒ 本趟不装（fail-closed）。

3) 守卫（下次开机）：
   记录有效？
     是：逐条 e[]：cur == e.patch  → 写 e.orig（我们亲眼见过的字），回读；
                    cur == e.orig  → 说明上次没写下去，跳过；
                    其它           → 外人字：不写，记日志，按策略拒绝。
     否（冷启动/记录坏）：**一个字节都不写**。cur == 编译期 orig → CLEAN；
                          否则 → 记 `gwhy=UNPROVEN`，本趟不装（拒绝），等人拔电池/换 UNINSTALL 卡。
   —— 窗口判据彻底删除（最多保留成日志字段 `gwin=`，永不作为写回理由）。

4) 日志：`gstale=0x<7-bit 位图>`（bit i = 站点 i 被恢复）+ `lstries=<loader_status.tries>`
   + `gsec=<t_install 秒>`。位图直接回答"哪几个"，tries 直接回答"这次上电 stub 跑了几次"。

5) 重入闩：在 journal 头里留 {u32 live_tick, u32 live_end}：
   install 成功后写 live_end = p_ticks()。
   下次 entry 开头：若记录有效且 p_ticks() > live_end + 余量 ⇒ 同一次上电的重入
   ⇒ 直接 return（不分类、不恢复、不 install），日志写 `when=reentry`。
   若 p_ticks() < live_end ⇒ 复位（时钟倒回去了）⇒ 正常走守卫。
```

- **代价**：约 120 B RAM + 70 行代码 + 一次 RAM 写/dcache clean（零卡 I/O、零 flash 写）；
  失败方向是"拒绝飞行"（相机要拔电池），不是"改坏固件"。
- **为什么不会把 10:15 的循环放回来**：跳板槽/站点残留一定来自**上一趟热启动**，
  而热启动的 journal 还在（fuse_kept 已证 DRAM 保留）；冷启动时 flash 重新装载，站点本来就是原厂，
  不需要恢复。两个方向都覆盖。
- **验证**（unicorn + 真机）：
  1. 干净冷启动 → `guard=0 stale=0`，零 store；
  2. 预置 residue + journal → 恢复 7/7，逐字回读，`gstale=0x7F`；
  3. 预置 residue + **无** journal → 零 store，`guard=2 gwhy=UNPROVEN`；
  4. journal 有效但 cur 被改成"固件字" → 零 store（绝不写编译期常量），日志打出来；
  5. journal CRC 坏 → 走 3；
  6. 连续两次 entry × 4 组（`tick` 前进/回退）→ 第二次被闩住，零 store；
  7. 真机：冷启动一趟（应 stale=0）→ 飞一趟 → 断电 → 再开机（应 `guard=1` 且 `gstale=` 与
     上一趟装过的站点一致）→ 再冷启动 + service 只读，站点应回到 §1 的 7 个字。

### 排序建议

| 优先级 | 动作 | 理由 |
|---|---|---|
| **立刻（不改代码）** | 任何"要验证功能"的上机前：**卡取出、拔电池 ≥2 分钟**再插卡开机；飞行中**不要热插拔卡** | 冷启动清 RAM ⇒ 守卫无事可做；不热插拔 ⇒ 不触发重入。今天就能消除 99% 的守卫写操作 |
| **下一版 P0** | D 的 1–4（journal + 精确字 + 删窗口写回 + 位图日志） | 把"写回"从猜测变成证据，同时保住 10:15 的修复 |
| **下一版 P1** | D-5（重入闩）+ `lstries=` | 关掉"边跑边被恢复"的真实入口 |
| **可选 P2** | C（邻域签名）作为 journal 缺失时的第二证据 | 纵深防御 |

---

## 7. 真机只读复核（明天让用户跑的一行命令）

### 7.1 一行命令

```
python private/guard-misjudge/scripts/read_sites.py --send
```

**操作顺序（缺一不可）**：

1. **把卡从相机里取出来**（卡根有 `GX9LDR.BIN` 就会执行载荷，必须在读之前排除它）；
2. **拔电池 ≥2 分钟**，装回（保证读的是 flash 装载后的干净 RAM，而不是上一趟的残留）；
3. 模式转盘 **P**，按住 **播放(▶) + AF/AE LOCK + 右方向键(→)** 再开机，按住约 3 秒后松手；
4. 屏幕出现简易诊断界面（不是实时取景）→ 插 USB → 确认设备 `04da:2370`（WinUSB）；
5. 跑上面那一行。

脚本只发 `0x5C` 读块（每个帧在发送前都过 `usb_read.assert_read_only()`），
共 12 个 1 KiB 块（7 个站点 + 版本字 + 钩子 + loader stub/跳板槽 + UI relay 窗口 + program 头），
把块和 `manifest.json` 存到 `private/guard-misjudge/out/<时间戳>/`。

**单站点最小版**（如果只想想看 OSD 一个）：

```
python private/servicemode/scripts/srv_ram.py --read 0x8407F9AA --send --out-dir private/guard-misjudge/out
```

（`--read` 会把地址对齐到 1 KiB 块并告诉你目标在块内 `+0x1AA`。）

### 7.2 读回来怎么判

| 结果 | 含义 | 下一步 |
|---|---|---|
| **7/7 == `guard_orig()`**，版本字 `0154`、钩子 `21 f6 e6 ff`、跳板槽 104×FF | 相机固件就是 §1 分析的镜像 ⇒ 守卫不可能误判固件字；`stale=4` 只能是残留 | 按 §6-D 改，但**不要**慌着回滚；先加位图日志确认"哪 4 个" |
| 任一站点 **≠ `guard_orig()`** | 这才是版本漂移；脚本会打印它被 `guard_class` 判成什么、`guard_put()` 会写什么 | **立即**上"只读守卫"（§6-A）或撤掉守卫，再按 §6-D 改；报告里附上这一块 |
| 任一站点 **== 本版补丁字**（`9E29F694` / `BB8DF61F` / … ） | 说明读的时候 RAM 没清干净（有上一趟载荷在跑）或拔电池没到 2 分钟 | 重做第 2 步，重读；不要在这个状态下下结论 |
| 版本字不是 `0154`/`0151` 或钩子不是两个已知值之一 | 相机固件不是我们以为的那一版 | 先查刷机记录；把整块 `0x8407D000`/`0x83E9F000` 留档再分析 |

判读逻辑已经写在脚本里（`VERDICT:` 行），它自己会给出"全 CLEAN / 有 OURS / 有 FOREIGN"三选一。

---

## 8. 如果读回全 CLEAN：守卫不是这次症状的原因，下一步查什么

真机症状是"开机前几秒正常 → 之后按钮/快门声/模式不对、会跳到摄像模式"。按日志时间线：

- `entry()` 在**开机 0.6–0.9 s** 到达 config 阶段（`t_entry`），`nova_boot_guard()` 是它**第一件碰固件的事**——如果守卫写坏了字节，
  症状应该在**第一秒内**出现；
- 真正改固件的是 `install()`：`t_install_ms`（绝对 ticks）13 趟全在 **3720–4127 ms**。

所以"前几秒正常 → 之后不对"**在时间线上更像 install 打的补丁**，不像守卫。可查的方向（都未证）：

1. **`OSD_APPLIER`（`0x0407F9AA`）是显示/OSD 分发器**——`OSDMENU=1` 会在菜单期改它的入口，
   它同时承载 `v[7]`(UI 平面) 和 `v[8]`(OSD 平面 enable)。若恢复路径没走完/被别的补丁覆盖，
   UI 平面和 OSD 的状态可能错位（"网格"、"花屏"类症状的历史见 `reports/navv62` §）。
2. **LUT 两个站点**（`0x0403F31E`/`0x0403F7B6`）在 AVIO 输出链上，`lutf=2` 说明它们被调用。
3. **"跳到摄像模式"** 若真是模式切换被触发，最像键记录/UI recv 站点（MUTE/MUTE2/UI_RECV）——
   但这张卡 `MUTEKEY=0 UIHOOK=0`，**这两趟飞行根本不会写它们**；只有旧版残留才可能。
   如果读回全 CLEAN，残留已被冷启动清掉，下一步应该用"位图日志"看守卫到底恢复过哪些站点。
4. **Fuse 计数**：`fuse_kept` 涨到 3 后第 4 趟会整趟不装（`fuse=recovered`/`NOVAFUSE.TXT`）——
   如果用户看到"某趟什么都没装"，先查这个，不要当成新 bug。

---

## 9. 复现与证据文件

```
private/guard-misjudge/
├── NOTES.md                      本文
├── scripts/
│   ├── analyze_sites.py          离线：1.51/1.54 对账、guard_class 逐站点重放、全镜像窗口扫描
│   ├── read_sites.py             真机：service 模式只读 7 站点 + 身份块（一行命令）
│   └── audit_logs.py             离线：13 份真机日志的 boot/stale/cleaned/fuse_kept 交叉表
└── out/
    ├── analyze_sites.txt         analyze_sites.py 的完整输出（含 42 行 guard_class 重放）
    ├── audit_logs.txt            audit_logs.py 的输出
    ├── sites.json                机器可读的站点对账结果
    ├── selftest151/              用 1.51 明文伪造的 12 个块 —— read_sites.py --analyze-dir 自测
    └── selftest154/              用 1.54 明文伪造的 12 个块 —— 同上（版本字/钩子识别自测）
```

复算（全部离线，约 3 分钟）：

```bash
python private/guard-misjudge/scripts/analyze_sites.py --verify-constants --json private/guard-misjudge/out/sites.json
python private/guard-misjudge/scripts/audit_logs.py
python private/guard-misjudge/scripts/read_sites.py --analyze-dir private/guard-misjudge/out/selftest154
```

**输入哈希**（只读）：

| 文件 | sha256 |
|---|---|
| `out/gx9_dec/03_program.bin`（1.51） | `72f1c9063ed462c6105f1f7ddfadef582d7c832a6aa394ce1e87a1790b03c65c` |
| `out/gx9_pkg/plain_step2b/03_program.bin`（1.54） | `1d9a2d77c815402468201cf4a4bb28a2a33aeb3e92a891dde23c2b4d91fa5e8b` |
| `out/gx9_dec/05_postboot1.bin` = `plain_step2b/05_postboot1.bin` | `d1e333a7aed0102fbf9b724e39da9167a395c572ae3f7425f2e7dd1f008599ee` |

---

## 10. 源码位置索引（复核用）

| 内容 | 位置 |
|---|---|
| 7 站点地址 / 原厂字 | `port/gx9/navv50/sites.h:43-47,87-92`、`mute_key.h:58-60`、`mute_key2.h:58-59`、`lut_hook.h:39-57`、`ui_queue.h:46-48`、`osd_off.c:21` |
| `guard_site/orig/patch/window` | `port/gx9/navv50/navanav.c:1372-1436` |
| `dec_bw` / `dec_bl` / `guard_class` | `navanav.c:1287-1302`、`1441-1456`、`1459-1471` |
| `guard_put` / `nova_boot_guard` | `navanav.c:1475-1527` |
| `entry()` 顺序（fuse → guard → ui_init → cfg → claim → install） | `navanav.c:5636-5865` |
| `cleaned=` 的含义 | `navanav.c:4044-4049`（`slot_is_our_stub`：`2591-2623`） |
| `boot#` 计数 = 卡上 `NOVABOOT.DAT`，每次 entry +1 | `navanav.c:4237-4256`、`5667` |
| fuse 记录在 RAM `0x00B2F000`、跨复位保留 | `port/gx9/navv50/fuse.h:82`（`FUSE_RAM_ADDR`）、`fuse.h:16`（为什么在 program 段外） |
| 1.54 差分 189 B / 4 段 | `reports/firmware-delta-1.54.md` |
| "机上 1.54 = step2b_real_loader.bin" | `reports/coldboot-stub-2026-12-12.md:11` |
| 热插会重跑 `entry()`（P1 缺口） | `reports/hotinsert-verify-2026-12-12.md:24,404` |
