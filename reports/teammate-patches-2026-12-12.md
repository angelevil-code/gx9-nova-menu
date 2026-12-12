# 队友补丁逐条分诊（13 条 · 对 dbfd18c / navv26）

> **日期**：2026-12-12
> **对象**：`FuchaZ/gx9-firmware-lab` → `patches/gx9-nova-menu/`，仓库 HEAD `66bb54c`（2026-12-12 01:39 +08）
> **我方基线**：`angelevil-code/gx9-nova-menu` @ `dbfd18c`（navv26，266,844 B / `3c1df6ae…`）
> **方法**：全量 clone 队友仓库 → 13 条补丁逐条 `git apply --stat` / `git apply --check` / 人工读 hunk；
> 另用 `git archive dbfd18c` 出一份干净副本，所有 apply 检查只在副本里做；关键站点用我方解密镜像
> `out/gx9_dec/03_program.bin`（base `0x03E80000`）逐字节复核。
> **证据分级**：**A** = 本轮直接读到的补丁/字节/文件；**B** = 多源互证；**C** = 单方声称（本报告的判断依据里不单靠 C）。
> **纪律**：**没有改仓库**——没有 `git apply` 到工作树、没有 commit；`git status` 与开工前一致（仍只有原有的
> ` M README.md`、` M docs/THIRD-PARTY.md`）。未动 `nova-gx9/port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、卡包。

---

## 0. 一页纸

**13 条逐条判完，结论是：5 条有可用的东西（1 条整条合 + 4 条部分合），8 条应弃（其中 `0007` 只留概念）。**

| 问题 | 回答 |
|---|---|
| 13 条里有几条还有价值 | **5 条**：`0001`（整条，构建可复现）、`0002`（只取 keyswallow 的触摸半）、`0006`（取其签名算法）、`0009`+`0010`（**有条件**，只有换可变字体/重打语言包时才有意义）。`0007` 只剩设计思路。其余 8 条弃（`0003/0004/0005/0007/0008/0011/0012/0013`）。 |
| 优先合哪三个 | ① `0001`（零载荷风险，先合；需一次性重签各载荷的 `protected-before.txt`）② `0006`+`0002` 触摸半（唯一真正的新设备能力，但必须**移植**不是贴补丁）③ `0009`+`0010`（条件项，最后做） |
| touch 补丁是否可用 | **代码级可用，但不能照贴**：站点与签名我在我们镜像上逐字节复核通过（入口 `0x4FF7E92D`、+4 `0x46162500`、身份字 `0xA9EB0201` 在 +0x1A），全镜像只有 1 个 BL 调用者 `0x041F8E54`；`0006` 对"BL 半字不能当签名"的诊断也是对的。**但公开的 0002+0006 原样仍装不上**：`in_window()` 要求 4 字节对齐，而触摸站点是 `2 mod 4`，`0006` 没有放宽这个守卫（§5.1(9)），必须在移植时改半字访问。它也只是"关闭触摸事件"的粗开关、不是触摸输入，且**不处理 fw_down/touch_hold**（上游 `fw.c:302-313` 有），"触摸不再驱动 AF 框"至今没有可复核的对照实验。 |
| 最该泼冷水的一条 | `0008`（AVPROBE）**根本不可 apply**：它改的 `nav_lut.h` / `nav_lut_img.c` 不在 `dbfd18c`，`0001`–`0007` 也不会创建它们；预镜像 blob 在我们仓库里也不存在。补丁集自身不完整。 |
| 最该纠正的一句 | `0011`/`0012`/`0013` 不是"新能力"，`0012` 干脆就是**把我方 navv19 的五项搬回去**（pix_guard / 选择性键过滤 / idgate 收养 / 周期 final 日志 / cardgate fail-safe），逐条都能在我们树里指到实现。 |

---

## 1. 下载与可复现性

```bash
git clone --depth 1 https://github.com/FuchaZ/gx9-firmware-lab.git
git -C gx9-firmware-lab log -1   # 66bb54c5875d1ae9f8ed961916d0fc7395242d5a
cp patches/gx9-nova-menu/*.patch out/teammate-patches/
```

13 条全部落在 `out/teammate-patches/`（另存 `README-teammate.md`、`build_navv4_local.sh`）：

| 补丁 | 字节 | sha256 前 16 | 形式 |
|---|---:|---|---|
| `0001-build-restore-link-scripts-portable-LLVM-env-for-cle.patch` | 11,002 | `7b8e48265cc585cd` | format-patch |
| `0002-feat-navv5-pages-SWALLOW-input-isolation-default-off.patch` | 174,745 | `1d9132b2c9517b48` | format-patch |
| `0003-camset-record-the-3-located-camera-row-writers-all-u.patch` | 6,667 | `146aa9c2b3dd2d37` | format-patch |
| `0004-p1-add-the-p_code_patch-port-cp_patch-camset-round-6.patch` | 20,716 | `ba02c85366748edb` | format-patch |
| `0005-feat-GX9-trim-drop-the-pages-the-GX9-already-has.patch` | 72,872 | `9f6fb164a50381af` | format-patch |
| `0006-fix-touch-site-signature-the-bl-bearing-word-is-not-an.patch` | 13,832 | `17893771329c35be` | format-patch |
| `0007-feat-navv4-AWAY-1-keeps-the-hook-installed-and-hidden.patch` | 28,382 | `66fef517fe953ae7` | format-patch |
| `0008-feat-avprobe-read-avio-slot-table.patch` | 34,710 | `126452acfb0da947` | 普通 diff |
| `0009-cjk-font-weight.patch` | 7,240 | `d7a32ea444559b1a` | 普通 diff |
| `0010-cjk-regression-test.patch` | 17,080 | `cc9bc13cbbc91cc2` | 普通 diff |
| `0011-our-line-2026-12-11.patch` | 63,011 | `de0bd658d013caab` | 普通 diff |
| `0012-navv19-transplant-2026-12-11.patch` | 787,969 | `0e8f174bc7f9f308` | 普通 diff |
| `0013-our-line-2026-12-12.patch` | 197,135 | `a1f761a686bac435` | 普通 diff |

**干净副本**：`git -C gx9-nova-menu archive --format=tar dbfd18c` → 临时副本，所有 `--check` 都在副本里
执行（补丁路径用相对 `../000N-*.patch`）；跑完已清理，用同一条命令可重建。这不是"在仓库上试"，
仓库工作树没被写过。

---

## 2. 分诊前提：dbfd18c 现在有什么

"我们是否已有"不是凭印象，先把我方 navv26 的相关实现摆出来（都是本轮读文件确认的 A 级证据）：

| 能力 | 我方实现 | 位置 |
|---|---|---|
| 按键记录发布者静音（假"发布成功"） | `mute_key.c`：`0x041B4EE4` 入口 `0xB085B530` → `0x47702001`（`movs r0,#1; bx lr`），安装前后都有站点字/调用者/CBZ 成功臂校验 | `port/gx9/navv26/mute_key.c`、`navv5` 起 |
| 选择性按键过滤（只吞菜单六键） | `MUTEKEY=2`：`0x041B5C2C bl 0x041B5150` → thunk `0x03E9F0E4`，清 `MUTE_MASK` 位，快门/AE-LOCK/电源放行 | `navv19/navanav.c:86-92`、`navv19/mute_key2.h` |
| 触摸 | **没有**：`p_touch_enable()` 是返回 -1 的桩；全树无 `keyswallow`/`ksw_touch` | `navv26/plat_gx9.c:115` |
| 花屏守卫（pix_guard） | `navv19/26`：**2048 采样** + 全 0/全 FF/alpha < 90%/全同色判定 + 200 ms×15 s 重试 | `navv19/navanav.c:314-315,640-660`；`navv26/navanav.c:373-374,793-806` |
| 身份闸门 + 收养自己的站点字 | `idgate_check(want_swap, want_mute2, want_uirecv, swap_patch, mute2_patch, uirecv_patch)`——原值或"本飞行自己的字"都接受 | `navv26/idgate.c:31,71-74` |
| 卡门 fail-safe | `card_file_present()` 只有 `-2`（fs_open 失败）算不存在，其余（含读失败）都算存在 | `navv26/cardgate.c:9-20` |
| 周期 final 日志 | `LOG_PERIOD_FRAMES 200`，不锁 `logged_final` | `navv19/navanav.c:230,1728` |
| LUT 引擎 | navv20 双站点（`0x0403F31E` BL + `0x0403F7B6` B.W）+ 按 LR `0x0403E07A` 分流；navv21 五档强度；navv26 `LUTPROBE` | `navv20`、`navv21`、`navv26/README.md` |
| 统一退出/恢复 + 逐站点回读 | `nova_release_run()` / `nova_release_finish()`：一份释放路径，`rep_add/rep_score` 回读站点字、OSD 位、LUT mode，日志 `rn=`/`rbad=`/`rel=`/`restore=` | `navv26/navanav.c:1574-1700` |
| 菜单页 | 9 页（Interface/Image Quality/Exposure/Focus/Video/Overlays/Looks/Operation/Audio 体系），真机翻页成立 | `README.md:41,62`、`navv26/nav_pages_v8.c` |
| 中文包 | 卡里实际用 `NOVALANG_NAVV19.BIN` 75,008 B / `7a5365dd…`（源自 navv10，12-09）；静态 `NotoSansSC-Regular` 400 生成 | `navv26/build_navv26.sh:66-67`、`reports/cjk-pack.md:41`、`reports/navv11-2026-12-09.md:220` |

> **注意**：`navv26` 是"一张卡 + CFG 开关"，默认全关时与 navv19 逐字节等价；它的发布形态决定了
> "合一个新功能"= 新增 navv27 目录 + 一个默认 0 的 CFG 键，而不是往 navv26 里塞。

---

## 3. 13 条逐条表

| 编号 | 内容（改了什么） | 我们是否已有 | 能否 apply 到 dbfd18c | 建议（合/弃/部分合） | 理由 |
|---|---|---|---|---|---|
| **0001** | 补 4 个链接脚本（`nova_payload_gx9.ld`、`navv4/navanav.ld`、`navv4/osd_stub.ld`、`novahold/novahold.ld`）+ `tools/env.sh` + `BUILD-LOCAL.md` + `fontlib.py` 字体路径改本地 | **没有**：`git ls-tree -r dbfd18c \| grep '\.ld$'` = 0；构建脚本却引用 `navanav.ld`/`osd_stub.ld`，干净 clone 无法构建 | **✅ 干净**（rc=0） | **合** | 只加构建/文档文件，不改载荷字节；填的是公开仓"clean clone 构建不了"的硬伤。4 个 `.ld` 的布局与 navv26 期望一致（基址 `0x00A13000`、`_end ≤ 0x00B33000`） |
| **0002** | navv5 页面：12 页/61 行/473 值 + `SWALLOW=0..3` 输入隔离（按键发布者 + 触摸构造器，默认 0）+ camset 骨架 + 测试；17 文件 +2427/−96 | **部分**：按键静音已有（更成熟的 `mute_key`/`MUTEKEY=2`）；页面是另一套（9 页，已上机）；**触摸没有** | **❌**：`navanav.c:1171`、`v4-edits.patch:68` 冲突（新文件本身可加） | **部分合**：只取 `keyswallow` 的**触摸半 + release 静默等待**；页面/按键半弃 | 页面是"DATA ONLY"，值只进我们自己的 store、不改相机（`nav_camset` 明确"SKELETON, not wired"），与我们 navv8"不骗人、按了有反应"方向相反；按键静音我们更成熟；触摸是唯一缺口 |
| **0003** | camset 三个已定位写者（Metering `0x04016008` / Focus `0x040265CC` / Quality `0x04026C78`）候选表，**全部 `verified=0`**、拒不写 | 无 camset；我方真实写入走白名单 + `eep_audit`（页 0/9 已上机） | **❌**：依赖 0002 新建的 `nav_camset.c/h`（"No such file"） | **弃** | 研究草稿，三个写者全部未验证；我们的写路径不同且已有真机结果，没有可合并的行为 |
| **0004** | `p_code_patch` 移植（入口名 `cp_patch`，带回读）+ camset 第六轮表；5 文件 +275/−18 | 我方 `plat_gx9.c` 的 `p_code_patch` 是 **no-op 桩**，且全树**没有任何调用者**；我的写路径不经过它 | **❌**：`build_navv4.sh:97` 冲突 + camset 新文件不存在 | **弃** | 实现没有消费者；camset 仍全部 `verified=0`。为一个没人调用的 API 合 275 行不划算 |
| **0005** | GX9 裁剪：删 Exposure/Focus 两页与 GX9 原生已有的行 → 10 页/46 行/416 值；9 文件 +458/−215 | 我方 9 页页面集已定、已上机；页面内容本来就不同 | **❌**：`check_navv4.py:159`、`nav_pages_v4.c:291` 等 5 文件冲突 | **弃** | 这是他们那条线的产品决策；我们的页面集/裁剪结论已在 navv6–navv26 里定过，不能拿他们的 10 页替换 |
| **0006** | 触摸签名修复：不再用含 BL 半字的 `SIG3` 做判据，改用入口 `0x4FF7E92D` + 邻接 `0x46162500` + 窗口内扫身份字 `0x0102EBA9`；加只读 32 B 探针与 `kswtsig/kswt0..7` 日志；5 文件 +126/−8 | **没有触摸实现**，所以"无从已有"；但该算法可独立搬 | **❌ 单独**：`check_navv4.py:639` 冲突 + `keyswallow.c/h` 不存在（它是 0002 的下游） | **部分合**（随触摸移植一起取，且必须先修 `in_window` 对齐守卫） | 诊断正确：我复算了 `0x041F8A94` 的 Thumb-2 BL，目标 `0x041FF84A` 是 8 字节 accessor，`imm10=6` 落在 `0x6xxx` 窗口内，callee 移动 >590 B 就翻成 `0xF007`；我们镜像上身份字确实在 +0x1A。**但按公开代码它装不上**：`touch_site_ok()` 第一步 `in_window(0x041F8A8A)` 因 `a & 3` 直接返回 0（见 §5.1(9)），所以 `kswst` 仍是 0x43；它也不解决 fw_down/touch_hold 语义。 |
| **0007** | `AWAY=1`：HOLD 到期不 `unhook()`，钩子留着但隐藏，按 `AWAYKEY`（默认 `0x408` AF/AE-LOCK+BACK）唤醒，`AWAYMAX` 兜底 10 min；3 文件 +270/−16 | **没有**；但 navv22 的设计目标正相反——"退出 = 回到相机标准状态"，且是一次性还原所有站点 | **❌**：`check_navv4.py:837`、`navanav.c:309/851`、`v4-edits.patch:69` 冲突 | **弃**（概念留档） | 与我们 navv22 的用户要求冲突；我们默认卡 `HOLD=0`（不按时间释放），根本撞不到"60 s 上限"；实现还依赖 navv4 的 `hook_swap`/`keyswallow` 结构。若将来要"免重启重开菜单"，应作为**显式 opt-in** 另立特性按 0007 思路重写 |
| **0008** | AVPROBE：只读 AVIO `0x86357328+0x13c/+0x140`、8 槽表 `0x86357f08/0x86357f28`、两个 image 基址的 mode/签名、全局表 `0x85EEE9FC`；`LUTWRITE=1/2` 写 kind=0/kind=1 槽 0 的 LUT section（写前备份、退出恢复）；5 文件 +407/−19 | 我方 LUT 走 navv20/21 双站点 + LR 分流，navv26 有 `LUTPROBE`；`0x0403E07A` 的含义我们已在 navv20 报告里复算并采纳 | **❌ 不可能**：`nav_lut.h`、`nav_lut_img.c` 在 `dbfd18c` 不存在，0001–0007 也不会创建；预镜像 blob `2bb6bab/6dd990d`（两个 `nav_lut` 文件）在我们仓库里 `git cat-file` 都是 "Not a valid object name" | **弃** | 补丁集自身缺 base（它改的是队友自己未提交的树）；`LUTWRITE` 是往 image RAM 写 LUT 的实验，默认关也不适合进产品卡。只把 AVIO 调用链事实当资料 |
| **0009** | CJK 字重：新增 `cjk_font(size)`，把 CJK 面固定到 `NOVA_CJK_WGHT`（默认 **300**）；`verify_glyphs.py` 同步；`en.txt` 重复行放宽；2 文件 +64/−7 | 机制没有；但**当前包不受影响**：我们用的是静态 `Noto Sans SC (TrueType).otf`（`usWeightClass=400`、无 `fvar`），包 `7a5365dd` 是 navv10 时代生成的 | **✅ 干净**（rc=0） | **部分合**：合机制，**默认值改 400**（我们 `LANG_MAX=128 KiB`，装得下 68 KB 的 Regular 块） | 对现包零收益（我们不是 VF）；只有换 `NotoSansSC-VF.ttf` 或重打语言包时才需要它。照抄 300 会把将来的包压成 Light，比现在的 Regular 还细 |
| **0010** | CJK 回归测试 `test_navv4_cjk.py` C1–C5（可装载/结构/UTF-8 对照/字形覆盖/**ink 中位下限**）+ 两个 build 脚本挂钩；3 文件 +339 | 无同等的包结构/字重回归测试 | **❌**：`build_navv4_local.sh` 不存在、`build_navv4.sh:162` 冲突 | **部分合**：只取测试，改编到我们的包/字号；build 钩子重写 | ink floor 是能抓住"字重掉回 Thin"的唯一硬指标（C5 中 F_ROW：Thin ≈0.343 / wght300 ≈0.419）；但阈值要按我们的字号/包重标定 |
| **0011** | 他们 12-11 的全量快照：字体 wght=300、LUT 页 help 分组、LUT 回放门控（LR `0x0403E07A` 清 section）、EDIT 焦点整页 recompose、`nav_reopen` 补装 OSDOFF、测试与 `v4-edits.patch`；16 文件 +629/−70 | 对应能力分散已有：LUT 强度 navv21、退出/恢复 navv22、自己的 edit band 重绘（`nav_editbands`）；无 `nav_reopen` | **❌**：`zh.txt:210`、`build_navv4.sh:162`、`nav_lut.h` 不存在等 | **弃** | 是他们分支的快照（`apply` 顺序里它接在 0009/0010 之后，文件已被改过），不是给我们的补丁；没有一项是 navv26 缺的能力 |
| **0012** | "navv19 五项复用"：pix_guard、keyfilter、idgate 收养、写日志单出口+周期 final、cardgate fail-safe，加 cancel 残留修复、测试时序断言；18 文件 +7312/−6379 | **五项全有**（见 §2）：pix_guard（我们 2048 采样，他们 8 点）、`MUTEKEY=2` 选择性过滤、idgate 接受本方 patch 字、`LOG_PERIOD_FRAMES 200`、cardgate 只有 `-2` 算不存在 | **❌**：`build_navv4_local.sh:1`、`check_navv4.py:1`（2172 行改写）、`navanav.c`（4891 行改写） | **弃** | 这就是**把我方 navv19 搬回给我们**；而且 pix_guard 采样点从 2048 降到 8，是退步 |
| **0013** | 他们 12-12 的快照：pix_guard 重开修复（`PIX_SAMPLES 8→64`、`PG_FORCE_AFTER=8`、`nav_reopen` reset）、首页语言行、统一释放+逐站点回读、LUT 强度；17 文件 +1627/−1324；README 明写"尚未上机" | 统一释放+回读 navv26 已有（`rn/rbad/rel/restore`）；LUT 强度 navv21 已有；无 `nav_reopen`；pix_guard 我们 2048 点 + 15 s 重试，强于他们的 64 点/8 帧强收 | **❌**：`en.txt:2318`、`zh.txt:219`、`check_navv4.py:900`、`nav_lut.*` 不存在等 | **弃** | 同 0011：分支快照，不是可合补丁；四项里三项我们已有且更强，剩下 `nav_reopen` 是"重开菜单"特性（见 0007，设计冲突） |

---

## 4. apply 检查明细（为什么只有两条干净）

| 编号 | 单独 `--check` | 首个冲突 / 缺文件 | 依赖 |
|---|---|---|---|
| 0001 | **rc=0** | — | 无 |
| 0002 | rc=1 | `BUILD-LOCAL.md` 不存在（0001 才创建）；`navanav.c:1171`；`v4-edits.patch:68` | 无（但基线是 `18e93af`） |
| 0003 | rc=1 | `nav_camset.c/h` 不存在 | 0002 |
| 0004 | rc=1 | `build_navv4.sh:97`；`nav_camset.c/h` 不存在 | 0002/0003 |
| 0005 | rc=1 | `check_navv4.py:159`、`nav_pages_v4.c:291` 等 5 文件 | 0002 |
| 0006 | rc=1 | `check_navv4.py:639`；`keyswallow.c/h` 不存在 | 0002 |
| 0007 | rc=1 | `check_navv4.py:837`、`navanav.c:309/851`、`v4-edits.patch:69` | 0002（keyswallow） |
| 0008 | rc=1 | `nav_lut.h`、`nav_lut_img.c` 不存在（补丁集里没有 base） | **无解**（需队友补未提交的树） |
| 0009 | **rc=0** | — | 无 |
| 0010 | rc=1 | `build_navv4_local.sh` 不存在；`build_navv4.sh:162` | 0001/0002 |
| 0011 | rc=1 | `zh.txt:210`、`build_navv4.sh:162`、`nav_lut.*` 不存在 | 0002/0008 |
| 0012 | rc=1 | `build_navv4_local.sh:1`、`check_navv4.py:1`、`navanav.c` 整文件改写 | 0002 |
| 0013 | rc=1 | `en.txt:2318`、`zh.txt:219`、`check_navv4.py:900`、`nav_lut.*` 不存在 | 0002/0008/0011/0012 |

**根因（A 级）**：队友的基线是 `18e93af`，我们的 HEAD 是 `dbfd18c`，中间隔了 **35 个 commit**。
其中 `a771bc0`（12-09 17:39，navprobe + 载荷封尾 + navv6 9 页 + hook 安全审计）改了 `navv4/navanav.c` 185 行（+134/−51）
和 `v4-edits.patch`（改动 328 行，+308/−20），所以 0002 哪怕只用 `git am` 也会在 `navanav.c` 和 `v4-edits.patch` 两处卡住；
0003–0007 是 0002 的下游，自然全断。

**另一个根因（补丁集自身）**：`0008` 的 `nav_lut.h`/`nav_lut_img.c` 在 `18e93af` 也不存在，`0001`–`0007` 也不创建它们
（我按 README 的顺序在干净副本上跑到 0007 后 `ls nav_lut*` → 不存在）。README 里 0008 的"本地 commit"栏写的是
"工作树（未提交）"，**它依赖的是队友自己没提交的树**——按 README 的步骤在公开仓库上复现不到 0008。

---

## 5. 重点四条深挖

### 5.1 0006 + 0002 触摸：唯一的新设备能力，但只是"抑制"，不是"输入"

**（1）站点字节我在我们镜像上复核通过（A）。** `out/gx9_dec/03_program.bin`（base `0x03E80000`）里：

```
0x041F8A8A: 2D E9 F7 4F   push.w {r0,r1,r2,r4-r8,sb,sl,fp,lr}   = 0x4FF7E92D
0x041F8A8E: 00 25 16 46   movs r5,#0 ; mov r6,r2               = 0x46162500
0x041F8A92: 04 46 06 F0   mov r4,r0 ; bl ...                    = 0xF0064604
0x041F8AA4: A9 EB 02 01   sub.w r1, sb, r2                     = 0x0102EBA9（+0x1A）
```

**（2）`0006` 的 BL 诊断是对的（A）。** 我按 Thumb-2 规则解码 `0x041F8A94`：h1=`0xF006`、h2=`0xFED9`，
`S=0`、`J1=J2=1`、`imm10=6`、`imm11=0x6D9` → `imm=0x6DB2` → 目标 `0x041F8A98+0x6DB2 = 0x041FF84A`；
该地址是 `ldr r0,[pc,#0xc]; ldr r0,[r0,#4]; bx lr` 的 8 字节 accessor。`imm10=6` 确实落在 `0x6000` 窗口里，
callee 移动 >590 B 就翻成 7、`h1` 变 `0xF007`。**"BL 半字不是身份"这个教训成立。**

**（3）全镜像调用者只有 1 个（A）。** 我扫了 `03_program.bin` 所有半字对齐的 BL：目标 `0x041F8A8A` 只有
`0x041F8E54` 一个调用者；顺手复核按键发布者 `0x041B4EE4` 恰好两个调用者（`0x041B5CA0`、`0x041B60E8`），
与我们 `mute_key` 的结论一致。**这说明 4 字节补丁只影响触摸事件构造器这一条路。**

**（4）但它不是"触摸输入"。** `keyswallow.h` 自己写得很清楚："no coordinate hand-off to our own menu …
navv4 still has no touch UI; touch is only kept away from the camera"。它做的是：菜单占屏期间，让相机收不到
触摸事件。**我们菜单仍然不能用触摸**。

**（5）真机证据链（B/C）**：
- 12-09 第一次真机 `SWALLOW=3`：按键 `kswinst=1`，触摸 **签名被拒 `kswst=0x43`**（安装失败，AF 框仍被触摸驱动）；
- `0006` 之后，他们的日志里出现 `kswinst=3 kswst=0`（Flight 2A/2B 等），菜单稳定 13–23 s——
  但**这与公开代码对不上**（见 (9)），只能当作"他们本地树"的证据；
- 但**"触摸不再驱动 AF 框"没有可复核的对照实验**——他们日志只能证明"装上了、没崩"，不能证明"手感没了"；
- `PROGRESS.md` 自己也把"触摸隔离复验"列在 H5 待办里。

**（6）真正的设计缺口：fw_down / touch_hold。** 上游 `fw.c:302-313` 的 `touch_after()` 有两条状态规则：
"菜单打开前已经按下的触摸必须留给相机"（`fw_down`）和"按住期间继续隐藏，直到手指抬起"（`touch_hold`）。
4 字节 `return 0` **不处理**这两种边界。如果装钩/退出的瞬间手指正在屏上，相机可能看到一个"按下"却永远等不到
"抬起"（AF 框卡住/对焦状态挂起）——这是首飞必须验的边界。

**（7）`0006` 自己还有一处自相矛盾（A）**：注释说"`p_peek32` 的非对齐读会 fault"，所以把 capture 基址对齐到
`0x041F8A7C`，但 `touch_site_ok()` 仍然直接 `p_peek32(0x041F8A8A)`（`0x8A` 是 2 mod 4）。他们 12-09 的真机
`0x43` 恰好证明这个非对齐读**执行了**（是"比较失败"而不是 fault）。我们 `plat_gx9.c` 的 `p_peek32` 就是
`*(volatile const u32*)`，ARMv7 正常内存会拆分；但既然要重写，就**按两个 `p_peek16` 读/写**或 `memcpy`，
把这个无谓风险去掉。

**（8）补丁集之外还有"真·触摸输入"。** 队友仓库里有 `p1-touch/touch_own.c`——`fw.c:302-313` 的逐行移植，
带 `fw_down`/`touch_hold`，还能把 `0x40000000|st<<24|x<<12|y` 推进队列（默认 NULL 钩子时只做"所有权/抑制"）。
它**不在 13 条补丁里**，需要 16 B trampoline（loader slot 104 B 已排到 +92：48 B swap stub + 28 B OSD +
8 B mute2 + 8 B LUT stub，只剩 12 B，**16 B 放不下**，要重排 slot 归属）、事件队列和 UI 触摸处理。若目标是"能用手指点菜单"，应当评估 `p1-touch`，
而不是把 4 字节 `return 0` 当终点。

**（9）按公开补丁原样，触摸站点装不上（A）。** `0002` 的 `keyswallow.c` 里 `in_window(a)` 有一条
"`if (a & 3u) return 0u;`"（4 字节对齐守卫，本来是为 key 字/记录/latch 的 word 读写的）；`0006` 的
`touch_site_ok()` 第一行就是 `if (!in_window(KSW_TOUCH_SITE)) return 0u;`，而 `0x041F8A8A & 3 == 2`
→ **必返回 0 → `kswst=0x43`，和修之前一模一样**。我逐行确认 0006 没有改 `in_window`，也没有绕过它。
这意味着两件事：① 公开的 0002+0006 组合**不能**让触摸站点装上；② 他们 12-09 晚真机日志里的 `kswst=0`
必然来自一个**与公开补丁不一致的树**（很可能本地放宽了对齐守卫但没重新导出）。移植时必须把这里改成
半字读/写（`p_peek16`/`p_poke16` 两次）或给触摸站点单独放宽到 2 字节对齐，否则"移植完还是 0x43"。

**结论**：`0006` 的算法可用、站点可复核；`0002` 的触摸半可以作为**默认关闭的粗粒度隔离**移植进 navv27，
但**必须先修掉 `in_window` 的 4 字节对齐守卫**，并补 fw_down 边界与对照实验——它不是"把补丁贴上去就能用"。

### 5.2 0008 AVPROBE：补丁集缺 base，且我们已经另走一路

- **不可复现（A）**：`0008` 修改 `port/gx9/navv4/nav_lut.h`（`index 6dd990d..3d187e2`）和
  `nav_lut_img.c`（`2bb6bab..ed4c014`）；这两个 blob 在我们的公开仓库里都不存在，`18e93af` 的
  `git ls-tree` 里没有 `nav_lut*`，按 README 顺序跑到 0007 也没有。**公开补丁集无法构造出 0008 的父状态。**
- **我们的 LUT 不是这条路（A）**：navv20 已经复算了 `0x0403E07A`——它不是"apply 的第二个直接调用点"的返回地址，
  而是 `pop.w {r4,r5,r6,lr}` 之后 `b.w 0x0403E990` 尾跳，所以 apply 入口的 LR 才是 `0x0403E07A`；
  navv20 因此新增站点 B（`0x0403F7B6 b.w`，LR=`0x0403E07A`）。`0008` 的 AVIO 探针回答的是另一个问题
  （AVIO 输出任务用哪个 kind/idx），对"把 LUT 应用到画面"不是必要条件。
- **LUTWRITE 是实验**：`LUTWRITE=1/2` 直接写 image RAM 的 LUT section（备份/恢复），默认关；他们自己的真机
  结果也只是 `lwmode=7`、全局表仍 0、画面无 LUT。这类写 RAM 的实验不该进产品卡。
- **可取的只有事实**：`0x86357328+0x13c/+0x140`、`0x86357f08/0x86357f28` 槽表、`0x0738D028/0x0739D888`
  两个 image 基址——这些是他们 `PROGRESS.md` §1.4 的静态结论，可当资料；不是合并项。

### 5.3 0007 AWAY：概念有价值，但和我们的"退出=回标准状态"冲突

- 我们的 navv22 是用户明确要求："**一旦我们不用 nova 的时候，我们得能回到相机的标准状态。**"
  所以退出路径是**一次性还原所有站点并回读**（`nova_release_run`），不是"留着钩子隐藏"。
- 我们默认卡 `HOLD=0`（`navv26/mk_cards_navv26.py:48`），不会触发 `MAX_HOLD_MS=60000` 的 60 s 上限；
  `AWAY` 要解决的"15 s/60 s 后菜单永久消失"场景，在我们卡上并不存在。我们的退出是显式操作
  （菜单最后一行 `Exit NOVA` / Fn2 / BACK+AFAE / EXITWATCH），退出后本来就应该回到标准状态。
- 若用户想要"退出后还能按键召回菜单、不用重启"，那是一个**新的 opt-in 特性**（例如 `AWAY=1` 的卡），
  应按 0007 的"隐藏态 + 唤醒键 + 兜底超时"思路重写进 navv26 的统一释放模型，而不是合这个依赖
  navv4 `hook_swap`/`keyswallow` 的补丁。风险点：钩子留着意味着固件代码一直是被改过的状态，
  与"标准状态"承诺矛盾；必须显式写在卡说明里。
- 真机状态：他们公开的 `PROGRESS.md` 日志里 `awayn=0`（没有进入过 AWAY），H5 待办；**没有 AWAY 真机证据**。

### 5.4 0009 / 0010 CJK：我们不受影响，但机制值得留

**（1）队友的诊断对，但针对的是 VF（A）。** 我直接读了 `C:\Windows\Fonts\NotoSansSC-VF.ttf` 的 `fvar`：

```
axis wght  min 100.0  default 100.0  max 900.0
```

`NotoSansSC-VF.ttf` 的 wght 默认确实是 **100（Thin）**；不设变体轴就按 Thin 出图，13–27 px 下 4-bit 量化后
整条笔画会归零——这就是他们 12-10 的"缺笔"回归。

**（2）我们的包不是用 VF 生成的（A）。** `port/gx9/cjk/fontlib.py:12` 的默认 CJK 面是
`C:\Windows\Fonts\Noto Sans SC (TrueType).otf`；我查了这个文件：`usWeightClass=400`、name 是
`NotoSansSC-Regular`、**没有 `fvar` 表**（静态 CFF）。我们卡里的 `NOVALANG_NAVV19.BIN`（75,008 B /
`7a5365dd…`）是 navv10 时代（12-09）生成的，`build_navv26.sh:66-67` 直接 pin 这个哈希拷贝，
**当前 navv26 卡不受 Thin 缺陷影响**。

**（3）若换 VF，应该 pin 400 而不是 300（A）。** 他们默认 300 是因为 `i18n_pack.c` 的 `LANG_MAX=64 KiB`，
Regular 块 68,288 B 装不下；我们的 `navv26/i18n_pack_v8.c:48` 是 **128 KiB**，装得下。照抄 300 会把将来的
中文包压得比现在的 Regular 还细。正确做法：合 `cjk_font()` 机制，`NOVA_CJK_WGHT` 默认 **400**，`0` 保留
"不改变字体自身默认"。

**（4）0010 的测试值得改编。** C1–C5 里最有价值的是 **C5 ink 中位下限**：Thin 的 F_ROW ≈0.343、
wght300 ≈0.419，阈值卡在中间就能抓住"字重掉回默认"的回归。C1–C4（可装载/结构/UTF-8 对照/覆盖）也是
我们现在没有的包级门禁。但阈值/字号/包路径要按我们的包重标定。

**（5）一个旁注（A，需 lead 判断，不在本次范围）**：我们 `out/` 里还有一个
`NOVALANG_NAVV19_ZH.BIN` 86,564 B / `a566cc28…`（12-11 的 36 条新译文，`reports/i18n-navy-2026-12-11.md`），
但 `navv26` 构建第 66 行 pin 的是旧的 75,008 B / `7a5365dd…`，**新包没有进 navv26 的卡**。
这和字重无关；只是提醒：真要动语言包，先确认到底该用哪一个包。

---

## 6. 合并建议（最多三个）与验证计划

### P0 —— `0001`：整条合（先做，零载荷风险）

**合什么**：4 个链接脚本 + `tools/env.sh` + `BUILD-LOCAL.md` + `fontlib.py` 字体路径。
**怎么合**：`git am 0001-*.patch`（format-patch，作者信息保留）；或 `git apply` 后单独 commit。
**为什么先做**：它不产生任何载荷字节，只让"clean clone 能构建"这件事成立；而且它和后面所有改动都不冲突。

**验证清单**：

1. `git apply --check` 已过（rc=0）；合入后 `git ls-tree -r HEAD | grep '\.ld$'` 应出现 4 个新 `.ld`，
   另有新增 `BUILD-LOCAL.md` 与 `tools/env.sh`（共 6 个新文件 + `fontlib.py` 修改）。
2. 同一棵树合入前后各构建一次 navv4：`sh port/gx9/navv4/build_navv4.sh`（`NOVA_CJK_FONT` 指向本机字体），
   产物 BIN 应**逐字节相同**（链接脚本只是把原本缺失的布局补回来，不改代码）。
   若在 `18e93af` 上构建，应得到 BUILD-LOCAL.md 记的 `ee57f176…`；我们在 `dbfd18c` 上构建则与"合入前"自比。
3. `sh port/gx9/novahold/build_novahold.sh`：产物应与已发布 `out/GX9LDR_NOVAHOLD.BIN` 相同（钉住哈希）。
4. **补 navv26 缺的两个脚本**：`port/gx9/navv26/navanav.ld`（2 行 `INCLUDE ../nova_payload_gx9.ld`）和
   `port/gx9/navv26/osd_stub.ld`（7 行，同 navv4）——0001 只补了 navv4/novahold，**没补 navv26**。
   然后 `sh port/gx9/navv26/build_navv26.sh`，比对 `out/GX9LDR_NAVV26.BIN` = 266,844 B / `3c1df6ae…`。
5. 检查 `tools/env.sh` 不会改变本机工具链：它只在 `LLVM_MINGW_BIN` 未设且找到 winget/系统 LLVM 时才改 PATH；
   我们的 `verify_all.sh` 不 source 它，确认合入后构建仍用 `tools/llvm`。
6. 把 `BUILD-LOCAL.md` 里队友本机路径（`D:/1Agents/LUMIX/...`）改成通用说明，避免把别人的盘符写进公开仓。
7. **重签保护基线**：删掉受影响载荷的 `port/gx9/navvN/out/protected-before.txt`（navv5 起、凡
   `PROTECTED_DIRS` 含 `port/gx9/navv4` 的），再跑 `sh verify_all.sh`；所有 40 个门禁应回到"只有 2 个
   设计内 KNOWN"，且已发布 BIN 的哈希不变（`test_*_guard.py` 钉住的 29 个 BIN）。

**风险**：低（不改载荷字节），但有一个**一次性的治理副作用**：`port/gx9/navv4` 是所有后续载荷的
`PROTECTED_DIRS` 输入，每个 `build_navvN.sh` 都会把当前清单和 `port/gx9/navvN/out/protected-before.txt`
比对；0001 往 navv4 里加了 2 个文件，**在已经跑过构建的机器上会让 navv5..navv26 的构建先拒绝**
（"a protected source changed BEFORE this build"）。处理：合入后删掉受影响载荷的旧
`out/protected-before.txt`（或统一重新生成基线），再构建；这是治理动作，不是代码问题。
唯一实质技术风险是 `.ld` 与冻结父载荷不一致 → 链接失败或哈希不同（构建会立刻抓到）。
**不要**用 0001 覆盖任何已有 `.ld`（它们现在是"新增"而不是"修改"）。

### P1 —— `0006` + `0002` 触摸半：移植成 navv27 的 `TOUCHSW`（默认 0）

**合什么（不是贴补丁）**：

- 新建 `port/gx9/navv27/`（照惯例从 navv26 复制），新增 `touchswallow.c/h`：
  - 从 `0002` 取：触摸站点 `0x041F8A8A`、原字 `0x4FF7E92D`、patch `0x47702000`、`poke_and_check`、
    失败即回滚、release 只在站点仍是本飞行 patch 字时还原；
  - 从 `0006` 取：`touch_site_ok()` = 入口 + `+4` + 窗口内身份字扫描；`SIG3` 只进日志；
    32 B 只读 capture（**按 `p_peek16` 读**，去掉非对齐 `p_peek32` 的自相矛盾）；
  - **修掉 `in_window()` 的 4 字节对齐守卫**：触摸站点是 `2 mod 4`，按公开代码 `touch_site_ok()` 第一行
    就返回 0（详见 §5.1(9)）。我们的实现要么给触摸站点单独放宽到 2 字节对齐，要么所有读写都走两次
    `p_peek16`/`p_poke16`；否则贴上去还是 0x43；
  - 不取按键半（`mute_key` 已有，且我们 `MUTEKEY=2` 更强）；不取 `SWALLOW` 的 bit1。
- 接线（navv26 比 navv4 简单，因为只有一条释放路径）：
  - `cfg` 加 `TOUCHSW=0/1`，默认 0；`entry()` 在 IDGATE 之后、首帧 compose 之前 install；
  - `nova_release_run()` 第一步 `touchswallow_release()`，并 `rep_add(KSW_TOUCH_SITE, KSW_TOUCH_ORIG)`，
    让 `rbad=`/`restore=` 覆盖它；
  - 日志加 `tsw=/tswst=/tswsig=`（失败时 `tsw0..7`）；
  - 借 `keyswallow` 的 release **静默等待**（30×2 ms，mask=0 且记录无待发码字）给 `mute_key_release()`/
    触摸释放用，避免退出瞬间漏发一个按键/触摸记录（我们现在是立即还原）。
- 若目标是"菜单能响应触摸"：另做 spike 评估 `p1-touch/touch_own.c`（补丁集之外），需要 16 B trampoline
  + 事件队列 + UI 触摸处理，工作量/风险都大于本条。

**验证清单（全部过才允许上机）**：

1. **字节门禁**：测试里钉死 `0x041F8A8A` 的 3 个字 + 身份字位置（+0x1A），并从 `out/gx9_dec/03_program.bin`
   现算；任何人换固件，测试先失败，而不是等到真机 `0x43`。同时断言**我们的** `in_window` 对
   `0x041F8A8A` 返回真（公开实现会返回 0，见 §5.1(9)）。
2. **unicorn**：install **必须成功**并读回 `00 20 70 47` → release → 读回 `2D E9 F7 4F`；全镜像 diff 只允许
   这 4 字节变化；`SWALLOW=0`/`TOUCHSW=0` 时 0 字节写。（这条能直接抓住"装不上"的回归。）
3. **fail-closed**：故意改坏签名 1 字节 → install 不写任何字节、`tswst=0x43`、capture 8 个字可读；
   站点被别人改过 → release 不覆盖（`tswst=0x46`）。
4. **等价性**：`TOUCHSW=0` 构建与 navv26 **逐字节相同**（帧/日志/站点/store audit），沿用 navv26 的
   `test_navv26_equiv.py` 风格。
5. **释放矩阵**：Fn2 / `Exit NOVA` / BACK+AFAE / EXITWATCH / UNINSTALL 五条路，每条都断言
   `rel=0`、`rbad=0`、`restore=ok`、站点字回到原值；安装后立刻释放（未进入菜单）也要还原。
6. **真机（需要用户）：**
   - **FL-A**：`TOUCHSW=0`，同序列 A/B 记录 fps（我们交互组基线 1.66–11.85 fps；队友声称按键 19.62、
     键+触摸 23.37，天花板 23.77）。
   - **FL-B**：`TOUCHSW=1`，日志 `tswst=0`；手指点菜单不应再移动 AF 框；退出后触摸 AF 恢复正常。
   - **边界**：手指按在屏上时开机装钩；手指按着退出；播放/录像中触摸；连点/长按。任一出现 AF 框卡住，
     立即换回 `TOUCHSW=0` 卡并记录。
   - 至少 2 次重复；每次 `intact/repairs` 与 `restore=ok` 都要在日志里。
7. **性能判据**：帧率回到 20+ 且没有新的 `repairs`/花屏；如果 AF 边界过不了，就只保留"菜单期间吞触摸"
   并把 `AWAY`/重开等留到以后。

**风险**：中。改的是固件代码 4 字节（可逆、有回读），但 fw_down 边界是真实的行为风险；
4 字节写在 2 mod 4 地址，首飞前最好改成两次 16 位写（或确认 `p_poke32` 在此核的非对齐行为，
他们自己的日志只证明了**读**是非对齐安全的）。

### P2 —— `0009` + `0010`：条件合（只有换 VF/重打语言包时才做）

**合什么**：

- `0009` 的 `cjk_font()`/`NOVA_CJK_WGHT` 机制，**默认值改为 400**（我们 128 KiB 够用），`0` 保留"不 pin"；
- `0010` 的 C1–C5 测试改编到 `port/gx9/cjk/` 与我们的包路径；C5 阈值按我们的字号/包重标定。

**什么时候做**：只有决定改用 `NotoSansSC-VF.ttf`（为了可调字重/统一字形来源）或重打语言包时。
当前卡用静态 Regular，合了也不改变显示；**不要**为了"看起来做了事"而现在合。

**验证清单**：

1. 用同一批汉字分别以 `wght=100/300/400` 生成三份包，C5 的 ink 中位数必须单调分开（100 < 300 < 400），
   证明测试真能抓住字重。
2. `verify_glyphs.py` 对最终包 0 mismatch（注意：现在直接跑我们 75,008 包会报
   `id … is not an English string (STALE?)`——因为包比当前 `en.txt` 旧；重打包前先对齐文本）。
3. 包块 ≤ `LANG_MAX=128 KiB`（`navv26/i18n_pack_v8.c:48`），文件头 NLNG/LBLK 结构自洽。
4. 真机：中文页/帮助/toast 逐像素对照（用 `make_preview.py` 的包内字形预览），确认笔画齐全、不发虚。
5. 若把新包接入卡：同步更新 `build_navv26.sh:66-67` 的 `NOVALANG_SHA/LEN` 和 `mk_cards_navv26.py` 的
   `PACK_LEN/PACK_SHA`，并重跑卡包门禁（`check_card_cfg.py`/`test_card_package.py`）。

**风险**：低（只动语言包/构建 pin），但会改变卡内容与哈希，必须走完整卡包验证。

---

## 7. 明确弃掉（8 条）及原因

| 编号 | 弃的原因（一句话） |
|---|---|
| `0003` | camset 三个写者**全部 `verified=0`**、代码自己拒绝写；我们的真实写路径（白名单 + `eep_audit`）已上机，没有可合并的行为。 |
| `0004` | `p_code_patch` 在我们树里是 no-op 桩且**全树无调用者**；camset 仍是未验证草稿。 |
| `0005` | 页面裁剪是他们的产品决策；我们 9 页集已定且真机验证，不能替换。 |
| `0007` | 与 navv22"退出=回相机标准状态"的要求正面冲突；我们默认卡 `HOLD=0` 不触发；实现依赖 navv4/keyswallow。概念留档即可。 |
| `0008` | **补丁集缺 base**（`nav_lut.*` 不在公开仓库，也不由 0001–0007 创建）；且我们的 LUT 已走 navv20/21 双站点。 |
| `0011` | 分支快照（不是给我们的补丁）；四项能力 navv21/22 已有，无新能力。 |
| `0012` | **就是我方 navv19 五项搬回去**（pix_guard/keyfilter/idgate/周期 final/cardgate），且 pix_guard 采样从 2048 降到 8，退步。 |
| `0013` | 分支快照；统一释放+回读、LUT 强度我们已有且更强；他们自己 README 写"尚未上机"。 |

**一句话原则**：`0011`/`0012`/`0013` 是"他们那条线"的历史快照，不是给我们仓库的补丁；
`0003`/`0004`/`0005` 是他们线的产品/研究草稿；`0008` 连父状态都复现不了。**只有 `0001` 和触摸线
（`0002` 的 keyswallow 触摸半 + `0006`）是真正对我们有增量的。**

---

## 8. 队友补丁集自身的问题（建议回给 lead / 对方）

1. **0008 无法复现**：README 说"0001–0007 `git am`，0008 `git apply`"，但 0008 的 `nav_lut.h`/`nav_lut_img.c`
   在 `18e93af` 不存在、0001–0007 也不创建。要么补一个包含这两个文件的 commit，要么把 0008 标成
   "依赖未提交工作树、不可复现"。
2. **基线过期**：`18e93af` → 我们 `dbfd18c` 已 35 个 commit，`navv4` 被 `a771bc0` 改过 185 行（+134/−51）；
   0002 起全部冲突。若还要维护这条线，应 rebase 到 `dbfd18c`（或至少说明"只对 18e93af 成立"）。
3. **0006 仍装不上触摸站点**（最硬的一条）：`in_window()` 的 `if (a & 3u) return 0u` 对 `2 mod 4` 的
   `0x041F8A8A` 直接判假，`touch_site_ok()` 第一行就返回 0；0006 把签名换掉后**症状仍是 `kswst=0x43`**。
   要么给触摸站点放宽对齐（并改成半字读写），要么把 `in_window` 拆成"字读窗口"和"代码站点窗口"两个函数。
   这也说明他们 12-09 晚 `kswst=0` 的那些真机日志来自**与公开补丁不一致的树**——需要他们确认导出的
   0002/0006 是否漏了本地改动。
4. **0006 的注释与代码矛盾**：`p_peek32` 非对齐读被说成会 fault，但代码和真机 `0x43` 都证明它能跑；
   建议改成 `p_peek16` 两次读，别留一个自相矛盾的"安全"注释。
5. **触摸缺对照实验**：所有真机日志只能证明 `kswst=0`（装上、没崩），没有"AF 框不再被触摸驱动"的 A/B；
   建议下一飞做"手指按住进菜单 / 按住退出"的边界，并把 `fw_down/touch_hold`（他们自己的 `p1-touch/touch_own.c`）
   接进来，而不是停在 4 字节 `return 0`。
6. **AWAY 没有真机证据**：公开日志里 `awayn=0`（没进入过 AWAY），H5 待办；如果要推这个特性，至少先飞 `AWAY=0` 回归 + `AWAY=1` 一次唤醒。

---

## 9. 附录：本轮做了什么、证据在哪

**下载/副本（都在 `out/teammate-patches/`）**：

- `0001…0013-*.patch`：13 条原文（sha256 见 §1）；
- `README-teammate.md`、`build_navv4_local.sh`：队友的说明与本地构建脚本；
- `extra/`：补丁集**之外**的材料——`touch_own.c`、`navanav-slot-ownership.patch`、
  `keyswallow-touch-probe.patch`、`verify_touch_sig.py`（从队友仓库 `p1-touch/`、`p2/` 直接取的原文），
  以及 `PROGRESS-teammate.md`（队友进度文档，用于核对真机日志字段）；
- `_check_clean.txt`：13 条对干净 `dbfd18c` 的单独 `--check` 原始输出；
- `_apply-sequence.txt`：按 0001→0013 顺序应用的 `--check` 原始输出（含冲突行）。

**关键复算脚本/命令（可重跑）**：

```bash
# 1) 站点字节与 BL 目标（本报告 §5.1）
python - <<'PY'
import struct
img=open('out/gx9_dec/03_program.bin','rb').read(); base=0x03E80000
w=lambda a: struct.unpack('<I',img[a-base:a-base+4])[0]
print(hex(w(0x041F8A8A)), hex(w(0x041F8A8E)), hex(w(0x041F8A92)))
# BL at 0x041F8A94 -> 0x041FF84A
h1,h2=struct.unpack('<HH',img[0x041F8A94-base:0x041F8A98-base])
S=(h1>>10)&1; imm10=h1&0x3FF; J1=(h2>>13)&1; J2=(h2>>11)&1; imm11=h2&0x7FF
I1=1-(J1^S); I2=1-(J2^S)
imm=(S<<24)|(I1<<23)|(I2<<22)|(imm10<<12)|(imm11<<1)
print("bl target", hex(0x041F8A98+imm))
PY

# 2) 全镜像 BL 调用者扫描（本报告 §5.1 (3)）
#    对每个 2 字节对齐位置解 Thumb-2 BL，统计目标 0x041F8A8A / 0x041B4EE4

# 3) VF 字重轴（本报告 §5.4 (1)）
python -c "from fontTools.ttLib import TTFont; f=TTFont(r'C:\Windows\Fonts\NotoSansSC-VF.ttf'); \
print([(a.axisTag,a.minValue,a.defaultValue,a.maxValue) for a in f['fvar'].axes])"
```

**本轮结论的证据分级**：§2 的能力表、§4 的 apply 结果、§5.1 的站点/BL/调用者、§5.4 的 fvar/OS2/包哈希
都是 **A**（我自己读的字节/文件）；§5.1(5) 的真机链是 **B/C**（来自队友 `PROGRESS.md`/日志清单，未拿到原始
LOG 逐行复核）；`0002` 的"12 页/61 行/473 值"和 `0005` 的"10 页/46 行/416 值"是 **C**（队友 README 口径，
我没有逐项数他们的页面表）。

---

## 10. 一句话给 lead

**13 条里真正值得动的只有两件：`0001`（让公开仓能构建）和触摸线（`0002` 的 keyswallow 触摸半 + `0006` 的签名）；
后者要移植成默认关闭的 `TOUCHSW`（**先修 4 字节对齐守卫，否则公开代码原样仍是 0x43**），并补 fw_down 边界与对照实验，
不能照贴。`0009/0010` 是换 VF 时才用的条件项；`0011/0012/0013` 是我方已有/被 navv26 覆盖，`0008` 连 base 都缺。**
