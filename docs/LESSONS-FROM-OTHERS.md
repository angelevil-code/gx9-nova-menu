# 别人是怎么做的（LESSONS FROM OTHERS）

> 写给后来的会话：**动手前先读这一份。**
> 材料：2026-12-13 通读/专项调研六份 —— 队友 FuchaZ、竞品 novax9、Luminol+Lumen、其余 GX9 UI、
> 「选片→应用」时序、首启读卡机制。本文件只做**合成与可执行化**，不复制任何人的代码。
>
> **版本基准**：仓库 HEAD `d7ad69a`（stage 2 文档提交；`port/gx9` 快照到 navv50）；工作树已走到 `navv52`/`navv53`，下面行号以
> **工作树 `nova-gx9/port/gx9/navv52`、`navv53` 为准**并逐条 `grep` 过。仓库快照里没有
> `navv52/navv53` 时，先 `sh sync.sh` 再按行号找；找不到就用函数名（都给了）。
>
> **证据标签**（比报告的 A/B/C 更直白，读的时候先看这个）：
> `[真机]` GX9 实机日志/像素/目视；`[离线]` 源码、反汇编、脚本可复算；`[推断]` 由前两者推出、未验；
> `[他述]` 对方自述、无独立证据。报告的 A/B/C/D 对应关系在 §8 说明。
>
> **引用约定**：文中 `reports/…:行` 指工作区 `nova-gx9/reports/` 的 2026-12-13 快照（`sync.sh` 会
> 把它们同步进本仓库 `reports/`）；`port/gx9/…:行` 指代码。引用前请重新 `grep`，行号会漂。

---

## 0. 一句话结论（十条以内）

1. **四家公开材料里，能读到源码的三家（FuchaZ/Luminol/Lumen）没有一家把「读卡 + 写 section」都塞进显示交换回调；novax9 的 spec 也是同一形状。** 共同形状是：
   选择时把表读进 RAM（一次），apply 只做 RAM→section，几何变化时先让出显示。（`reports/set-path-2026-12-13.md:11-28`，[离线]）
2. **我们的 navv52 已经比六份报告新**：页类型判定、RAM-only look、载荷封尾、`rbad`、`apfix`、
   键位提示条、分半色卡（navv53）、NLUT 转换器都已落地；**别再从头做一遍**（§3.0）。
3. **首启不加载是结构问题，不是重试问题**：钩子挂在「挂载请求消息」处理路径里，同一趟开机只有
   一次机会；按键不产生挂载请求，所以「随便按一个键」没用。（`reports/firstboot-2026-12-13.md:21-29,421-465`，[离线]）
4. **胶片页 SET 复位尚未定案，但「`filmpend=0` 是 SET 在读卡」不是铁证**：navv51 日志是 `page=7`
   （没落在胶片页），navv52 日志 `page=6` 但 `setpage/setbr` 全 0（那一趟根本没按 SET，或按键没解码）。
   （`reports/set-path-2026-12-13.md:24-26,266-281`；`out/hwlog-2026-12-13-navv52-film.log`，[真机]）
5. **最大隐患不是技术，是协作**：我们和 FuchaZ 跑在同一台相机、共用 `0x03E9F098` 起 104 B 跳板槽，
   双方守卫都假设「没有别的写者」。一次掉电最坏是「拒绝 + 键全死 + 拔电池」。（`reports/read-fuchaz-full-2026-12-13.md:45-70`，[离线]+[推断]）
6. **今晚最便宜的高价值四件事**：几何变化让出交换；hook 侧永不持卡；`prevopen=`；`dsb sy` 包装
   `plat_flush`。四条都不改变正常路径，都能离线验证（§3.1）。
7. **别人也没解决**：novax9 的 AF 拉伸/菜单冻结/2 s banding、Luminol「init 成功后 1 秒崩」、
   FuchaZ 的 33³ 与像素 oracle、Lumen 的防砖闭环。**不要把「他们修过」当事实**（§5）。
8. **内容差距最直观**：novax9 96 条菜单 / 326 张表；我们 48 条 look / 12 个卡槽。NLUT 数据层已能
   1:1 转换（`tools/nlut2novalut.py`，[离线]），但**逐条出处/许可没审计完之前不上正式卡包**（§7）。
9. **对外可审计性差距**：novax9 公开了 `CAPTURE-LUT-SPEC.md` 和免密钥镜像校验器；我们只有中文
   `docs/LUT-PIPELINE.md`，没有英文合同文档、没有第三方可复算的发布物（§3.2-B11）。
10. **许可证记牢**：NOVA/我们/FuchaZ/novax9 都是 **MIT + Commons Clause（禁售）**；Luminol 是 MIT
    （可借代码，须保留版权）；Lumen **无 LICENSE**（只学思路）；NAJMAH 的 CC0 与其打包的 NOVA
    许可不兼容（§7）。

---

## 1. 生态地图：GX9 上有哪些项目、各自到哪一步、谁有什么真机证据

> 星数/推送时间为 2026-12-13 17:07 +08 抓取（`read-others` §1）。GitHub core API 当时限流，
> 星数会漂，引用时带日期。

| 项目 | ★ | 真机能力（到哪一步） | 已知缺陷 | 与我们关系 |
|---|---:|---|---|---|
| **我们** `angelevil-code/gx9-nova-menu` | 7 | **有**：navv45 首次 install+LUT 上屏（约 1 s 后复位）；navv50 连续 136 s 稳定、菜单可用、整趟关 OSD；navv51 三列 864 菜单；navv36 取景+JPEG 都有 look | 首启不加载；胶片页 SET 复位未闭环；中英混；1280×720 几何未防；无第三方复算发布物 | 本体 |
| **FuchaZ** `FuchaZ/gx9-nova-lab` | 11 | **有**：多趟 flight；864 全宽 + 三级焦点（`0020`）；LUT apply hook 只搬 RAM；`0023` L2 分组 + SET 即时生效 | 本地材料落后远端 3–4 版；`0x83F79020` 自相矛盾；选择路径仍在 `hook_swap` 调用树里读一次表；欠像素 oracle | 队友，`18e93af` 分叉；我们是他补丁的参考树 |
| **novax9** `hoangphi01/novax9` | 30 | **有**：国行 + 欧盟机；整包刷写只差 354 B；96 条菜单 / 326 张表；saved-JPEG 链已修；公开 spec | AF 半按拉伸、菜单 ~2 s banding、Olympus 镜头菜单冻死均**未解决**；`MC282e` 未验；flash 可逆性自相矛盾 | 竞品/最值得学的对外工程 |
| **NAJMAH** `Mujito123/NAJMAH---…` | 1 | **无**：README/Reddit 明示未上机，只有 Unicorn 仿真；9 张图是仿真 framebuffer | 用我们的 loader base 与 FB 地址；CC0 与 NOVA 的 Commons Clause 不兼容；XPan 框线按 864 算而非 640 成像区 | 第三方移植，**不背书** |
| **Muyky** `Muyky/gx9-film-test` | 1 | **自述**：GX9LDR v5.2 USB 纯 RAM 注入 + 3D LUT + HUD/胶卷架；仓库 0 图 0 日志 | 无重试（和我们的 stub 同构）；5×7 点阵；无测试；单点 hook | 参考；`0x05` 跳过 luma 的独立证据 |
| **Luminol** `LumiMod/Luminol`（S5/S5D） | — | **有**（S5 真机）：MIT；268 行 Stage-1；按键触发装载；`LIST.TXT` + owner 记账；17³/33³ 四面体 + 4×4 Bayer | 无运行时看门狗（init 返回后崩不计数）；插件无内存隔离；文档写 2×2/146.8 KiB 已过期 | **架构与判据**的主要来源；代码可借（MIT） |
| **Lumen** `wynnmod/lumen`（S5M2） | 6 | **有**（43 张机内菜单截图）：DFS_Mount 返回点钩子、四分类菜单、双主题、Guarded Setting、`osd_mount` | **无 LICENSE**；没有 LUT 选择/应用实现；防砖桩自述「尚未真机跑通」 | 只学思路/接口形状 |
| **GM-STORM1** `JoshuaStorm/gm-storm1`（GM1） | 2 | **无**：pre-hardware，仿真器 + `demo.gif` | 未上机 | 720×480 Rust UI；右侧浮板 330 px；A-B 真分割 |
| **NOVA 上游** `frxncyyy/nova` | — | **有**（GX80）：864×480 舞台、Bento→货架→详情→浮卡、Barlow、24 块 CC 色卡 | 非 GX9；`p_ui_call` 在 GX9 是空桩 | UI/数据模型源头（MIT+Commons Clause） |

**读表要点**

- 「有真机」不等于「链条闭环」：novax9 有真机照片，但三个显示类 bug 至今未修；FuchaZ 有真机，
  但 `0023` 的 SET 即时生效仍把读表放在按键路径；我们自己的 navv50 有真机，但 SET 复位未闭环。
- 「没真机」不等于「没价值」：NAJMAH 的 864×480 像素读数、GM-STORM1 的浮板布局、Muyky 的胶卷筒
  绘制，都是可借的**离线**资产；只要在文档里标 `[他述]`/`[离线]`，不要写成事实。
- 同族大项目（LumiMod/LumixTool 127★、Lucas-Qh-Lai/lumix-s5-all-in-one 117★）本轮只登记未读正文；
  它们是「S5 桌面工具/模块化固件」的量级参照，不是 GX9 结论来源（`reports/read-others-full-2026-12-13.md:49-51`）。

---

## 2. 共识规则（各家都遵守的；括号里是反例与边界）

> 这九条不是「建议」，是四路独立材料 + 真机事故共同收敛出来的**结构约束**。违反任何一条，
> 症状通常不是报错，而是「相机复位/冻死/花屏/设置不生效」。

| # | 规则 | 谁/证据 | 反例与边界 |
|---|---|---|---|
| **R1** | **两段式**：选择/开机时把表读进 RAM 并打包；apply 只做 RAM→section | FuchaZ `0013:1258-1259`；novax9 spec §4；Luminol `lut17.c:5836-5846`；Lumen 渲染回调不做 SD I/O（`reports/set-path-2026-12-13.md:229`，[离线]） | FuchaZ 的「选择确认」仍在 `hook_swap` 调用树里读一次 2 KB；**一次小读被硬件容忍，不是零 I/O 的证明**（`:235-240`）。 |
| **R2** | **写在固件自己的低频提交点**，不在每帧交换回调 | FuchaZ `0x8403E990`；novax9 `0x0403f31e`；Luminol `apply_current_mode()` 只在选择/配置回调（`:230`，[离线]） | 别把「低频」理解成「可以读卡」；提交点仍只搬 RAM。 |
| **R3** | **显示/编码热路径禁止 SD I/O**（读、写、日志、READY 都算） | FuchaZ READY 写进 `hook_swap` → 插卡即重启（`0015:1195-1196`）；Luminol 铁律 4；Lumen 文档+代码双写（`:231`，[真机]+[离线]） | 我们的 navv52 用「卡所有权互斥」降低了重入，但 hook 侧仍会在 task 空闲时拿卡；**互斥 ≠ 零 I/O**（§3.1-B2）。 |
| **R4** | **选择只改状态**；每帧只做 RAM 工作；强度调整只做内存混合 | FuchaZ `nav_lut_set` 只重打包一次；novax9 菜单只改索引；Luminol `set_strength` 判等零 SD 重读（`:232`，[离线]） | 「只改状态」不等于「状态可以丢」：CFG 超长静默截断会让 `AWAY=1` 丢失（FuchaZ 616 B 卡丢第 529 字节，`read-fuchaz:551`）。 |
| **R5** | **几何变化先让出显示**：不跟相机抢；每帧重读 w/h/stride；稳定后按新几何重画一次 | novax9 #5/#7/#9 + `v0.1.3-fixfreeze`（`:233`，[他述]）；我们 navv48 每帧重读（`navanav.c:4048-4058`，[离线]） | fixfreeze 只解决 AF 半按冻死，**菜单仍冻、拉伸仍在**；方向对，不是照抄就灵（`read-novax9:229-236`）。 |
| **R6** | **fail-closed，但收编自己的残留**：站点只接受「原厂字 / 本版钩子字」；自己的旧字要收养，不要一律拒 | FuchaZ `idgate` 收养 + `leftover_recover`（`read-fuchaz:390`）；我们 `nova_boot_guard()` 三态（`navanav.c:1578-1617`，[离线]） | 在**共用一台相机**的前提下，「别人的字」会真的出现；一律拒会误伤队友，最坏「拔电池」（§3.0 后的协作风险）。 |
| **R7** | **卡侧是硬门**：FAT32/8.3、机内格式化、mount 记录存在才读；**不在 mount 回调里做重活/重试** | Luminol `0xA402`、Lumen `DFS_Mount` 返回点、CHDK 写保护（`firstboot:82-87,149-155`，[离线]） | Luminol 未来设计是「回调只置 `sd_mounted=1`，uiTSK 心跳里重试」——**不是**在回调里同步加载（`firstboot:69-80`）。 |
| **R8** | **先计数、后进 payload；成功要晚到的收条** | Luminol `consecutive_fail++` 在 `entry()` 前、返回 0 才清（`read-luminol:182-207`，[离线]） | Luminol 只盖「init 期间/头坏/CRC」，**盖不住 init 返回 2 秒后崩**；我们的 `fuse.h` claim/prove 已更严（`firstboot:698-724`，[离线]+[真机] `fuse_kept`）。 |
| **R9** | **熔断/守卫记录放在镜像装载范围之外**，且跨复位可读；别放 `.bss`/program 段内 | 我们 `FUSE_RAM_ADDR=0x00B2F000`（`fuse.h:82,124-127`，[真机] `fuse_kept`）；Luminol `S5BootGuard@0x07202000` 在 `03_program` 尾洞（`read-luminol:203`，[离线]） | FuchaZ 的 `GX9BOOT.RUN` 是**卡上文件计数**，不是 RAM 熔断；两套别混。放段内 = 每次开机被清零，永远数不到 3。 |

> **一句话版本**：**「选」的时候把表读进 RAM（一次）；「应用」的时候只从 RAM 搬进 section；
> 显示/交换回调不做卡 I/O；相机换几何时先让出显示；卡没就绪时不要在挂载回调里死磕。**
> （`reports/set-path-2026-12-13.md:244`）

---

## 3. 我们能借的（按「能不能今晚做」排序）

> 每条格式：**借什么 → 改哪里 → 怎么验**。`[真机]`/`[离线]`/`[推断]` 标在证据处。
> 共 24 条：7 条已落地（§3.0）、9 条今晚（§3.1）、6 条本周（§3.2）、2 条更晚（§3.3）。
> 「今晚」= 纯绘制/纯日志/纯离线，不新增 hook、不改正常路径、能离线验证。

### 3.0 已经借到手的（7 条，别再重复做）

| # | 已落地 | 位置（工作树） | 备注 |
|---|---|---|---|
| L1 | **载荷封尾自检**（GX9S 40 B：fmt/abi/fw/len/crc/flags；坏包裸回原厂） | `navanav.c:230,6055-6087`；`kit/payload_seal.py` | 失败**静默 return 0**，不写日志不补丁；与 FuchaZ `0018` 同思路但我们的策略是「旧格式必须恰好止于 size 字」 |
| L2 | **释放后逐站点回读 `rbad`**，且只审计本趟真装过的站点 | `navanav.c:2945-2970`（`rep_add/rep_score`），日志 `:4828` | FuchaZ 第一趟 `rbad=1` 是误报，因为审计了没装的站点；我们的 `rep_add` 只在真装时登记，已避开 |
| L3 | **`apfix` 固定图像路径计数** | `navanav.c:4941,4960`；`lut3d_relay_apfix()` | 证明回放/固定图被正确跳过；novax9 用 `0x05ec0b4c==0x3001` 旁路，两条判据可互证 |
| L4 | **按页类型判 SET** + **look RAM-only + 看门狗补读** | `ui.c:402 ui_page_is_film()`；`navanav.c:2201,2706`；`navanav.c:2176-2194,3419-3428`；`looks_grid.c:53` | set-path 改动 A/B 已落地；**AWAY=0 仍走 navv51 的旧 I/O**（`navanav.c:6290-6296`），这是有意的等价性，不是遗漏 |
| L5 | **分半色卡**（上=原色，下=过 look） | `navv53/looks_grid.c` + `tools/mk_swatches_split.py` + `navv53/swatch_split.h` | 12×24×2×3=1,728 B；navv53 只改绘制，`navanav.c/ui.c` 与 navv51 逐字节相同（`navv53/README.md`） |
| L6 | **底部键位提示条** | `ui.c:154-156`（`HINTS_Y0/HINTS_H`）、`:714-733`（keycap 框+文案） | read-others 的「今晚最便宜的变好看」已经做了 |
| L7 | **NLUT→NOVALUT 转换器** | `tools/nlut2novalut.py`（`--list/--all/--verify/--selftest`） | 数据层 1:1 重打包，不重采样；**许可/出处审计未完成前不要上正式卡包**（§7） |

> 另外两条**已在 fuse 里**、不要照 Luminol 重做：先自增再进 payload（`fuse.h:24-45`）、
> 跨开机粘滞（`FUSE_ST_FUSED` + 32 B 记录，`fuse.h:75-90`）。`firstboot:698-724` 已逐条对照。

### 3.1 今晚就能做（9 条）

**B1｜几何变化先让出交换（novax9 fixfreeze 的正确一半）** `[离线]`
- 改哪里：`navanav.c:4048-4058`。当前几何一变就 `compose(r.front, r.stride)` 并继续抑制，
  等于和相机抢。加 `st.geom_hold`：变化帧先 `st.geom_hold=2..5`、更新 `geo_*`、`geochg++`、
  **`return 0u` 让这一帧真实交换**；随后每帧递减，归零时 `st.composed=0`，下一帧按新几何重铺。
- 判据：变化帧 `hook_swap` 返回 0、后续 N 帧仍返回 0、再之后 `composed==1` 且 `geochg>=1`；
  旧 `band_buf` 不被新 `stride` 越界写（`band_buf` 是 864×48，`navanav.c:1296`）。
- 为什么先做：它不碰卡、不碰 LUT，能离线用 harness 注入 864×480→1280×720 验证；也是
  `out/hwlog-2026-12-13-navv51-film.log` 里 `w=1280 h=720` 最像的一类问题。
- 证据：`reports/set-path-2026-12-13.md:332-371`；`reports/read-novax9-full-2026-12-13.md:324-331`。

**B2｜hook 侧结构性地「永不持卡」，日志先进 RAM 环** `[离线]`
- 改哪里：`navanav.c:1281 hook_io_begin()` 加上下文参数：从 `hook_swap_body()` 调用时
  `hook_io_begin(1)` **永远返回 0**（task 持卡与否都不拿卡，只 `iodefer++`）；
  `entry()`/watchdog 调 `hook_io_begin(0)` 才正常拿卡。再把 `hook_log_periodic/final/persist`
  （`:2837-2839`）改成写 256 B RAM 环，只在安全上下文（下次开机最早处/用户动作）落盘。
- 判据：`hookio=0`（新增字段，hook 侧尝试拿卡次数）；`iodefer` 只在 task 持卡时涨；
  `test_navv43_io.py` 的 I1/I6 扩到「AWAY=0 + 第一次开胶片页」断言 `p_fopen/p_fread` 全 0。
- 注意：这会把「release 时写 final 日志」从交换回调推到下一个安全点；**日志可以晚，卡不能碰**。
- 证据：`reports/set-path-2026-12-13.md:302-330`；`reports/read-luminol-lumen-full-2026-12-13.md:626-631`。

**B3｜`hook_swap` 首句的 tick 回退守卫（补 entry 之前的窗口）** `[离线]`
- 改哪里：`navanav.c:3840 hook_swap_body()` 第一条可执行语句：
  `if (st.t0 && p_ticks() < st.t0) { leftover_recover(); return 0u; }`——不重放、不写卡、不 compose。
  同一判定要进 `osd_off.c:144 osd_vis_filter()`（直接读 tick 字 `0x05ED1BF4`，不调固件函数）。
- 判据：软关机后第一次交换的 `p_ticks()` 若小于上一趟 `st.t0`，`stale` 置位、`left>`0、不产生
  任何 `p_*`/`fs_*`；门禁断言「守卫必须是首句 / 这条路径无 I/O / 无 compose」。
- 为什么：我们 navv47 守卫只覆盖 `entry()` 之后（`reports/navv47-2026-12-13.md:249-250` 自己写了边界），
  而残留站点可能在载荷被调起前就执行。FuchaZ 的 `0017` 正是补这个窗口。
- 证据：`reports/read-fuchaz-full-2026-12-13.md:265-277`。

**B4｜`prevopen=`：上一趟关机时菜单是否开着** `[离线]`
- 改哪里：`navanav.c:2144 nav_persist()` 落盘时多写一个 magic + `menu_open` 字节；
  `entry()` 在 `nova_boot_guard()`（`:1578`）之前读它，日志加 `prevopen=`；
  建议把现有 `stale=` 改名 `latereboot=`（fuchaz 的 `stale` 语义是「遇到过新开机」，与我们不同）。
- 判据：上一趟菜单开着关机 ⇒ 下一趟 `prevopen=1`；连续 3 次「菜单开着正常关机」不得因此误熔断
  （与 `fuse.h` 的 OK 判据一起看）。
- 价值：把「白屏/复位」从抽签变成事前可判的高危标记（FuchaZ 白屏的充分触发条件）。
- 证据：`reports/read-fuchaz-full-2026-12-13.md:279-283`；`reports/read-fuchaz-full-2026-12-13.md:532`。

**B5｜首启四个观测字段：`lstries/lsopen/lsbytes/lsret`** `[离线]`
- 改哪里：`navanav.c:4686` 的 boot 日志行加四个字段，直接读 `loader_status`（`0x03E9F100`）；
  失败分支 `:6085` 的静默 return 之前也记一笔（但**不要写卡**，只进 RAM 环）。
- 判据：`lstries` 跨开机累加；失败那趟 `lstries=2` ⇒ 进过 stub；`=1` ⇒ 根本没进。
  这一条能把「挂载失败」和「stub 的 `fs_open` 失败」分开，是首启分诊的关键。
- 证据：`reports/firstboot-2026-12-13.md:585-590`。

**B6｜`plat_flush` 后补 `dsb sy`** `[离线]`
- 改哪里：`plat_gx9.h:105` 现在只是 `dcache_clean`；在 `navanav.c` 加 `nav_flush()`
  = `plat_flush()` + `__asm__ volatile("dsb sy" ::: "memory")`，替换 `:1828,1880,3027` 三处。
- 判据：cached 写显示 buffer 后、uncached 别名读之前，`dsb sy` 必须出现；
  grep 断言 relay/fixed/flush 路径都有。`lut_hook.c:544-556` 已经对 section 写做过，显示 buffer 还没统一。
- 代价/收益：三条指令，防「花屏/彩条/软关机后绿屏」；FuchaZ 的 §38 真机事故就是 `dmb` 只排序不保证完成。
- 证据：`reports/read-fuchaz-full-2026-12-13.md:297-301`；`reports/read-novax9-full-2026-12-13.md:253-254`。

**B7｜Cb/Cr 轴序的「非对称节点」回归 + `parse_num` 前导零** `[离线]`
- 改哪里：`tools/` 加 `test_novaluts_cbcr.py`（20 行核心）：33³ identity 里取暖节点
  `(iy=4,icb=3,icr=5)` 必须得 `(32,24,40)`，镜像冷节点得 `(32,40,24)`，中性节点保持 `(32,32,32)`；
  进 `verify_all.sh`。再加一条「`.cube` 分数前导零」用例：`0.0909` 不能被读成 `0.909`（10×）。
- 判据：恒等表**不能**作为轴序测试（对 Cb/Cr 交换对称，测不出来）；必须非对称。
- 证据：`reports/read-fuchaz-full-2026-12-13.md:303-310`；`reports/read-fuchaz-full-2026-12-13.md:569`（`parse_num`）。

**B8｜8.3 文件名构建门禁** `[离线]`
- 改哪里：`verify_all.sh` 或 `check_navv4.py` 加一条：所有卡上路径 `A:\...` 必须是
  `8.3` 大写、无 `/ \ : ..`。Luminol/Lumen 都在这上面吃过 `0xA402`。
- 判据：故意放一个 `NOVALUTS.BIN`（10 字符主名）应被门禁拒绝；`GX9LDR.BIN` 通过。
- 证据：`reports/read-luminol-lumen-full-2026-12-13.md:670-675`；`reports/firstboot-2026-12-13.md:82-87`。

**B9｜按住 DISP 的 A|B「闪比」** `[离线]`
- 改哪里：`ui.c` 的按键映射/`navanav.c:2706` 附近，按住 DISP 时每 200–300 ms 在
  `LUTSTR=0` 与当前值之间切换，松手恢复；**UI 必须写清「这是交替闪比，不是真分割」**。
- 判据：GX9 没有「只对左半帧 apply」的接口（novax9/GM1 的真分割是整帧管线不同）；闪比是退化方案，
  不能宣传成分割。
- 证据：`reports/read-others-full-2026-12-13.md:133-135`。

### 3.2 这周（6 条）

**B10｜右侧浮卡（216×~400）覆盖列表** `[离线]`
- 改哪里：`ui.c:293 page_build_film()` / `looks_grid.c` 的绘制路径，把「选中详情」从整页改成
  右半屏卡片（x≈564..779），左边保留 6–8 格；**只画右半屏，不 memset 整屏**，否则会闪。
- 前提：navv53 的分半色卡先落地；两者不要同一趟上机（单变量原则）。
- 判据：860×480 截图逐像素对照；`looks_grid` 的滚动/命中区域不变。
- 证据：`reports/read-others-full-2026-12-13.md:125-127,168-172`。

**B11｜英文 `CAPTURE-LUT-SPEC`（对外接口合同）** `[离线]`
- 改哪里：从 `docs/LUT-PIPELINE.md` §2（section 字段）、§6（门闸）、§8.6（NOVALUT 格式）抽一份
  英文 `docs/CAPTURE-LUT-SPEC.md`，去掉私有实现/日志字段/卡包细节；README 链接。
- 判据：FuchaZ/Muyky/novax9 能按它逐条对照并说「一致/不一致」；写明
  「no key, no loader, no payload source；if it disagrees with your hardware, trust the hardware」。
- 价值：novax9 最成功的动作不是技术，是这份合同；我们缺它，导致别人无法独立复核我们。
- 证据：`reports/read-novax9-full-2026-12-13.md:293-300`。

**B12｜安全机身表 + IBIS 停机规则写进用户面** `[离线]/[真机]`
- 改哪里：`docs/USAGE.md` 顶部 + 卡根说明：① 听到咔哒/撞击 = IBIS 在上电，立即**电池+卡一起拔**，
  等 ~20 s，只装电池；② 列出已测机身（`DC-GX9` 国行 V1.5 / `0x0151` 或 `0x0154`），
  `MC282e`/日版**未测**，守卫会拒绝；③ 拔卡=原厂作为第一句话。
- 判据：卡包/文档里能一眼看到三条；守卫日志打 `guard=model/ver/op`。
- 证据：`reports/read-novax9-full-2026-12-13.md:346-356`；`reports/read-novax9-full-2026-12-13.md:249-257`。

**B13｜CFG 从扁平文本换成 A/B 双槽 + CRC + 版本** `[离线]`
- 改哪里：`navanav.c` 的 `cfg_load()`（`navanav.c:5958`）+ `NOVAUI.CFG` 读写层；
  两槽交替写、monotonic generation、IEEE CRC32、长度前缀；读失败保留旧槽，不整份清空。
- 判据：拔电/半写后仍能读到上一份完整配置；616 B 卡不再丢第 529 字节。
- 证据：`reports/read-luminol-lumen-full-2026-12-13.md:658-662`；`reports/read-fuchaz-full-2026-12-13.md:551`。

**B14｜运行时 `.cube` 4 槽 + 33³ 流式解析** `[离线]`
- 改哪里：`tools/`/`lut_cfg.c`；FuchaZ `0018` 的做法：`a:\LUT00.cub..LUT03.cub` 流式→9³/33³、
  16,104 B 静态工作区、无 libc/无堆、delta 模式；先只做 host 验证，不急着上机。
- 判据：33³ 表转出的 2916 B body 与 `cube2novalut.py` 逐字节相同（`id33/warm33`）；
  修掉 `parse_num` 前导零后 `0.0909` 正确。
- 风险：33³×3=107,811 B，16 KB 工作区必须 delta/流式；先回答「一晚上还是一周」再排期。
- 证据：`reports/read-fuchaz-full-2026-12-13.md:347-348`；`reports/read-fuchaz-full-2026-12-13.md:440-445`。

**B15｜档位资格位地图（10bit 的靶标）当参照，不重扫** `[离线]`
- 改哪里：不改代码；把 FuchaZ 的 `tools/gx9_quality_slots.py` + `out/gx9_quality_slots.json`
  拿来做离线复算（222 处调用 / 186 条 slot↔档位名；`table[slot]` 是主判别，`sb` 是次级）。
- 判据：复算 222/222 命中再采信；`verified` 保持 0，只做真机单字段差分。
- 证据：`reports/read-fuchaz-full-2026-12-13.md:333-343`。

### 3.3 更晚 / 只学思路（2 条）

**B16｜4×4 Bayer 三档抖动（只在做 CPU 17³/33³ 时）** `[离线]`
- 借什么：33³ 关=`+4`、STD=`[-1..+8]`、STRONG=`[-8..+15]`；17³ 关=`+8`、STD=`[-2..+17]`、
  STRONG=`[-16..+31]`；均值严格 3.5/7.5（零直流）；V-Log 自动升 STRONG；Y/色度用不同相位。
- 为什么不是现在：GX9 的实时 LUT 是硬件 9³×6-bit，**抖动救不了**；只有我们做 CPU 33³ 直出时才用得上。
- 判据：精确整数节点处三值分布 33³ STD=1:14:1 / STRONG=5:6:5；关档必须是 0-LSB 恒等。
- 证据：`reports/read-luminol-lumen-full-2026-12-13.md:505-596`（含脚本复算）。

**B17｜Lumen 的 Guarded Setting / 单写者服务总线** `[离线]`
- 借什么：自定义 ID **落盘永远落原厂值**，用户意图存 SD KV，开机再拼回；写时 `preserve_mask`
  保留同字内原厂位。两个功能抢同一张表时，一个当写者、另一个只声明（同名服务跨 owner 返回 -2）。
- 什么时候：等我们真要把「档位/胶片 look」写进 NAND 时再评估；现在上是过度设计。
- 证据：`reports/read-luminol-lumen-full-2026-12-13.md:363-385,676-678`。

---

## 4. 我们必须规避的（20 条，都是别人用真机代价换来的）

| # | 不要做 | 代价/证据 | 正确做法 |
|---|---|---|---|
| A1 | **在显示交换回调里做任何卡 I/O**（读、写、日志、READY） | FuchaZ `896881c1` 插卡即重启；我们 navv45/46 复位循环（`read-fuchaz:369-375`，[真机]） | 选片只 latch；读/写进 watchdog；hook 侧日志进 RAM 环（B2） |
| A2 | **加大 `SETTLE`/盲等更久**解决显示问题 | FuchaZ 3000→10000：第一次正常、第三次白屏；`flips=11/960ms`，只是换抽签时刻（`read-fuchaz:360-367`，[真机]） | 用 `0x05EC0B4C`（`0x1001`=live、`0x3001`=playback）或平面表做结果态判据 |
| A3 | **把装载点前移到 `0x8407CF9A`**，或把「拍一张才出菜单」当机制 | FuchaZ 自己复盘「时机太早」；他的「拍一张」已被用户反馈撤回（`firstboot:248-288,684-693`，[真机]） | 往后（`0x0407D046`）加第二次机会，或卡侧修挂载；不要往前 |
| A4 | **在 stub 内 `dly_tsk` 重试**（尤其持 M1=0x19 时） | stub 152 B 已用满；重试 20×100 ms = 按住媒体锁 2 s，可能越重试越不 ready（`firstboot:595-628`，[离线]） | 只做 c1「第二次触发」；重试放载荷/任务侧 |
| A5 | **hook 热函数/禁用站点**：`0x04230A02`、`0x041C7E80`、`0x8405056C`、`0x841BAFC0`、`0x8407CF9A` | 分别是 ISP commit ~1236/s、stills builder 每帧、函数入口 `lutcalls=0`、读卡后关机、FS 未就绪插卡必崩（`read-fuchaz:405-414`；`read-novax9:249-257`） | 只挂冷调用点/低频 dispatcher；先量 fire-rate 再决定 |
| A6 | **写 display-compositor / OSD plane-enable / IBIS 寄存器** | novax9 `SAFE_RULE.md` §5：boot/restart loop（`read-fuchaz:411`，[他述]） | 我们的 `OSDOFF` 走 `v[8]/v[9]` 记录字段，不写使能寄存器；保持 |
| A7 | **读 `0x40000000` / `0x70000000..0x80000000`** | 冻结相机，后者实测必须拔电池（`read-fuchaz:410`，[真机]） | 只读已核验的 map 区间 |
| A8 | **掩码式清键**：清 `record+0x00`、`MUTE_MASK` 的 `0x8`（组 B 是拨盘 2 负方向） | `+0x00` 是 writer 输入（上一帧掩码）⇒ 所有按住键变「新按下」；组 B 清拨盘（`read-fuchaz:321-325,563-564`，[离线]） | 按「最后一个消费者按位消费」；组 B 不清拨盘 nibble；判据 `kfcleared` 不随拨盘涨 |
| A9 | **用硬编码页号做 SET 分支**（`ui_page_index()==6`） | navv51 现场 `page=7` 时 `filmpend=0`，分支根本没到（`set-path:283-300`，[真机]） | 用 `ui_page_is_film()`（已落地）；page 常量与 `page_build_film()` 同源 |
| A10 | **把「没还原」和「根本没装」混进一个 `rbad`** | FuchaZ 第一趟 `rbad=1` 是误报（审计了 `kswinst=0` 的站点），原话「分不清比没有更糟」（`read-fuchaz:285-289`，[真机]） | 只审计本趟 `rep_add()` 登记过的站点（我们已这么做） |
| A11 | **同名字段两义 / 用 `when=final` 快照判 live** | 日志里两个 `pixz`（8 点 vs 2048 点）→ 白查半天并撤回两份报告；final 快照不是运行态（`read-fuchaz:119,183,554-556`，[真机]） | 字段加前缀/单位；判 live 用运行中日志或显式快照探针 |
| A12 | **用固件默认值验证偏移**（「偏移错但碰巧是 0」） | `eep_ow_a` 只有 2% 非零，三个 camset 字段处全 0 ⇒ 默认值验不出对错（`read-fuchaz:327-331`，[离线]） | `verified` 保持 0；只做真机单字段差分 |
| A13 | **照抄兄弟的版本白名单/alpha 阈值** | FuchaZ 只写 `{0x0151,0x0154}`，本机 `0x0153` 被拒；pix alpha 60% 照 GX80，GX9 健康帧只有 37.5%（`read-fuchaz:145,168`，[真机]） | 先读本机版本字/健康帧统计，再定阈值 |
| A14 | **一次改多个变量上机** | FuchaZ 卡了两天的最深原因之一；我们 12-12 也因一次改三样浪费 6 次上机（`read-fuchaz:377-384`，[真机]） | 每趟报告写「本趟唯一变量」；A/B 对照 |
| A15 | **把「完全起不来」的结论套到「能开机」**；**扩大拒绝面** | FuchaZ 把 v6 黑屏结论套到能开机场景；`idgate` 只接受原厂字 ⇒ 掉电后「拒绝+键全死+拔电池」（`read-fuchaz:386-391`，[真机]） | 按场景分级；自己的旧钩子字要收养；别人的字先问再判 |
| A16 | **单元测试全绿=没问题**；欠像素 oracle | navv42 删活性断言后永假变异仍全绿；FuchaZ 从 `0019` 欠到 `0023`（`read-fuchaz:393-401`，[离线]） | 功能断言与页面像素解耦；`SKIP_*` 出现即视为欠债 |
| A17 | **签名/影子相同仍以为会重传** | 固件比较忽略 byte3，相同就静默跳过；「重启后 LUT 要再点一次」（`read-fuchaz:202,567`，[真机]） | 单调 serial/nonce；换表必换签名；A→B→A 连拍验证 |
| A18 | **相信文档/注释胜过代码**；**声称 flash 可逆却没有配方** | Luminol 文档写 2×2/146.8 KiB，代码是 4×4/292.6 KiB 堆；novax9 install 说「不可逆」、safety 说「可刷回」且无步骤（`read-luminol:598-606`；`read-novax9:533-535`） | 引用带 commit/行号；「可回原厂」必须三步可执行并真机验证 |
| A19 | **在关机路径写卡**（FS 已卸载） | Luminol 把「能写卡」与「只能写内存」用固件时刻切开；关机钩子里禁 SD I/O（`read-luminol:237-249,631-632`，[离线]） | 关机路径只写 RAM；落盘留到下次开机/用户动作 |
| A20 | **用 CC0 打包 MIT+Commons Clause 代码** | NAJMAH 声明 CC0 却打包 NOVA（MIT+CC），许可不兼容；且未上机（`docs/THIRD-PARTY.md`，[离线]） | 任何再分发保留 Commons Clause；不背书第三方二进制 |

---

## 5. 别人也没解决的（诚实清单：不要把希望寄托在不存在的机制上）

1. **novax9 AF 半按拉伸**：fixfreeze 只去掉冻死，拉伸仍在；只有 Olympus 12-40 确认；作者只有 MF 镜头，
   无法本地复现。新触发条件：降曝光补偿。（`read-novax9:504-510`，[他述]）
2. **novax9 菜单 ~2 s banding**：0.1.3 已知问题表写 Not fixed；fixfreeze 未被原报告者确认。
   （`read-novax9:512-514`，[他述]）
3. **novax9 Olympus 镜头菜单冻死**：测试者 2026-12-13 明确「still freezes」。（`read-novax9:516-518`，[他述]）
4. **novax9 AF 框/峰值线画在菜单上**：已知问题 Not fixed；我们给的「整趟关 OSD」可行，但代价是
   水平仪/直方图一起没。（`read-novax9:520-523`，[他述]）
5. **novax9 区域包 `MC282.upd` vs `MC282e.upd`**：没检查 e 包；Muyky 明说没测；作者说会回报，无下文。
   （`read-novax9:525-527`，[他述]）
6. **novax9 flash 可逆性**：install/get-started 说不可逆，safety 说可刷回；没有原厂包 sha256、
   回刷步骤、回刷后 policy/EEPROM 状态、debrick 工具。（`read-novax9:533-535`，[他述]）
7. **novax9 热插/软关机重载**：one-shot loader 决定换卡文件必须拔电池 ~30 s；我们的对应问题是
   「首启不加载，开两次」。两边都把「用户操作规矩」当工程解。（`read-novax9:554-556`，[他述]+[离线]）
8. **Luminol 运行时看门狗**：`entry()` 返回 0 即清 `consecutive_fail`，所以「init 成功、2 秒后崩」
   永远不进 safe_mode；`entry()` 无超时；失败被记成 `BAD_HDR` 与「头坏了」同码。（`read-luminol:226-235,682-705`，[离线]）
9. **Luminol 插件隔离**：全部同处 RWX 竞技场，无 MMU/MPU；野指针崩整机；owner 记账在异步回调里
   会记错；没有配置迁移/版本升级。（`read-luminol:329-355,691-695`，[离线]）
10. **FuchaZ 的 33³ 运行时与像素 oracle**：`.cube` 4 槽只有 host 测试，未上机；`SKIP_*` 构建欠了
    三次；「上机前没有全量绿，这是已知代价」。（`read-fuchaz:393-401,440-445`，[他述]+[离线]）
11. **Lumen 的防砖闭环**：README 自己写「尚未在真机上完全跑通验证，请勿视为兜底保障」。
    （`read-luminol:703`，[他述]）
12. **我们自己的两个**：首启不加载（根因未定）、胶片页 SET 复位（未闭环）。**这两条没有外部答案**，
    是下一阶段的主线；别人的经验只能缩小搜索空间，不能替代上机分诊（§3.1-B5）。（[真机]+[推断]）

---

## 6. 我们相对的位置（事实，不吹）

> 只写有证据的；「真机」必须有 GX9 日志/像素/目视，「离线」必须有源码/脚本。

| 维度 | 我们到哪 | 证据 | 与别人比 |
|---|---|---|---|
| **装机形态** | 一次性 loader 钩子（早已刷好）+ 卡上 RAM-only 载荷；152 B stub 中转 `0x00A13000` | `CURRENT.md`；`reports/firstboot-2026-12-13.md:825-839` | 刷写面比 novax9 小得多；但多一层 stub，且首启只来一次 |
| **真机稳定性** | navv50 连续 136 s 不崩；守卫+RAM 熔断+OSD 整趟关；navv51 菜单可用 | `CURRENT.md` 阶段总结；`reports/read-others-full-2026-12-13.md:29` | 运行时自愈比 novax9/FuchaZ 强；但只在自机验证 |
| **菜单/UI** | 864 三列 + 三级焦点 + 底部 keycap + 分半色卡（navv53） | `ui.c:154-156,714-733`；`navv53/README.md` | 结构接近 FuchaZ/Luminol 一路；还没有 NOVA 的详情页/浮卡/Barlow |
| **LUT 能力** | 9³ 硬件表 + 双站点 + nonce/dsb + 强度持久化；取景+JPEG 都有 look（navv36，真机） | `docs/LUT-PIPELINE.md`；`CURRENT.md` | 工程化（PSNR/灰轴/差异矩阵）强于 novax9；内容量（48 look/12 槽）弱于 novax9（96/326） |
| **安全工程** | 载荷封尾（GX9S）+ 开机守卫 + RAM 熔断 + `rbad` 回读 + `apfix` + IDGATE/SAFE | `navanav.c:230,1578,2945,6055`；`fuse.h` | 运行时自愈强；对外可审计性弱（没有公开 spec/verifier/安全机身表） |
| **未闭环** | 首启不加载；胶片页 SET 复位；中英混；1280×720 几何；33³；无第三方复算 | `CURRENT.md`；`out/hwlog-2026-12-13-navv52-film.log` | 这五项别人也没全解决；novax9 强在内容/文档，弱在显示类 bug |
| **协作风险** | 与 FuchaZ 共用同一段 104 B 跳板槽；两套守卫都假设「没有别的写者」 | `reports/read-fuchaz-full-2026-12-13.md:45-70` | 这是当前最该先谈的事，不是抄代码 |

**一句话**：我们不是「落后」，是**强在运行时自愈与真机菜单、弱在内容量/对外可审计性/协作边界**。
下一阶段不要同时补三块；先按 §3.1 的四条把「不崩、能诊断」做扎实，再谈内容与 UI。

---

## 7. 许可证与礼貌（哪些代码能借、哪些只能学思路）

> 这一节是硬约束，不是客套。引用别人材料时**带 commit/日期**；数字/结论会漂
> （Luminol 的「防火墙区间数」、Lumen 的插件上限都改过多次，`read-luminol:735`）。

| 项目 | 许可证 | 我们能做什么 | 不能做什么 |
|---|---|---|---|
| **上游 NOVA** `frxncyyy/nova` | **MIT + Commons Clause**（禁售） | 移植/修改/分发，保留版权+Commons Clause 条款 | 售卖「价值主要来自该软件」的产品/服务；去掉 Commons Clause |
| **我们** `gx9-nova-menu` | 同 NOVA（`LICENSE-NOVA.md`） | 同上 | 同上；第三方再分发必须保留 |
| **FuchaZ** `gx9-nova-lab` | 仓库 **MIT**；补丁派生自 NOVA（MIT+CC） | 读补丁/文档、特性级移植；复制代码需同时满足 MIT+CC 并注明 | 把他的补丁当「独立 MIT」直接搬走；他不欠我们结构一致 |
| **novax9** | **MIT + Commons Clause**；无完整源码 | 读 spec/issue/发布资产；NLUT 数据可转换（须审计出处） | 抄菜单/引擎代码（没有）；售卖其软件/数据；暗示 Kodak/Fuji 官方 |
| **Luminol** | **MIT** | **可借代码**（保留 `Copyright (c) 2026 LumiMod` + MIT 文本）；优先借骨架/语法 | 把 S5 固件地址当 GX9 地址；忽略 MIT 声明 |
| **Lumen** | **无 LICENSE 文件** | 只学思路/接口形状（`osd_mount`、guarded setting、service bus） | 复制任何代码；引用其数字不带 `78558e1` |
| **NAJMAH** | 声明 CC0，但打包 NOVA（MIT+CC） | 只看其像素读数/布局（且它未上机） | 使用/再分发其二进制；CC0 不能覆盖 NOVA 的 Commons Clause |
| **Muyky / GM-STORM1** | 本轮未逐一核实 | 当思路/UI 参照 | 当事实；复制代码前先读 LICENSE |

**对外互动三条**（来自 `AGENTS.md` §5.11 与 FuchaZ `PROJECT-MAP` 的引用规则）：

1. **每次提问/回答附一条我们自己的真机发现**，不做单纯索取。我们给 novax9 #7 的 OSD 平面字段 +
   「读卡别进显示回调」就是范例（`reports/read-novax9-full-2026-12-13.md:231`）。
2. **外部结论只能写「参考/旁证/据称」，不得进「已验证」表**；进 `CURRENT.md` 前必须我们自己的
   门禁/真机日志证明一次（`reports/read-fuchaz-full-2026-12-13.md:38-43`）。
3. **给回去**：9³ 为什么是硬上限（`0x0403E828` 的 8 条立即数求和 729）、
   `0x00B2F000` 熔断计数器位置、相机菜单打开 ~2 s 切 1280×720 的具体时间点、
   「任务优先级让死代码首次执行」——这四条是 FuchaZ 材料里的空白（`read-fuchaz:600-606`），
   可以主动给。

---

## 8. 信息来源（每条带 URL 或 文件:行号）

### 8.1 六份合成材料（工作区 `nova-gx9/reports/`；`sync.sh` 会同步进本仓库）

| 文件 | 行数 | 本文件主要用了哪几节 |
|---|---:|---|
| `reports/read-fuchaz-full-2026-12-13.md` | 614 | §0（协作/共用跳板）、§2（逐节）、§3（10 条可借）、§4（5 条规避）、附录 A/B/C |
| `reports/read-novax9-full-2026-12-13.md` | 812 | §1（架构/逐项对照）、§2（F1–F15）、§3（8 条可借）、§4（NLUT）、§5（13 条未解） |
| `reports/read-luminol-lumen-full-2026-12-13.md` | 746 | §2（装载/熔断）、§3（插件）、§4（LUT/抖动）、§5（10 条可借）、§6（18 条未解） |
| `reports/read-others-full-2026-12-13.md` | 203 | §1（项目表）、§2（UI 对照/像素读数）、§3（8 条 UI）、§4（缩略图/浮窗/XPan） |
| `reports/set-path-2026-12-13.md` | 482 | §1（四家时序）、§2（五条共同规则）、§3（我们改哪里 A/B/C）、§5（许可） |
| `reports/firstboot-2026-12-13.md` | 860 | §1（四家）、§2（固件五门）、§3（唤醒动作）、§4（策略）、§6（队友对照）、§7（熔断） |

### 8.2 外部 URL（按项目）

- **FuchaZ**：<https://github.com/FuchaZ/gx9-nova-lab>；`PROGRESS.md` §34（`0023` SET 即时生效）；
  `patches/gx9-nova-menu/0023-row-groups-activate-2026-12-13.patch`；
  本地快照 `out/sweep1213/fuchaz/repo`（HEAD `30c7b7da`）与 `out/fuchaz-1213/PROGRESS3.md`。
- **novax9**：<https://github.com/hoangphi01/novax9>；`docs/CAPTURE-LUT-SPEC.md` §2/§4/§6；
  `docs/DEVELOPER.md`；`docs/SAFE_RULE.md` §5；`docs/IMPORTANT_NOTICE.md`；
  issues [#5](https://github.com/hoangphi01/novax9/issues/5)、[#7](https://github.com/hoangphi01/novax9/issues/7)、
  [#9](https://github.com/hoangphi01/novax9/issues/9)；release `v0.1.3-fixfreeze`；
  `code/verify/`（免密钥校验器）。
- **Luminol**：<https://github.com/LumiMod/Luminol>（commit `292e96e`，MIT）；
  `plugins/lut17.c:2172-2218`（4×4 Bayer）、`:4568/:4658/:4786`（deferred SD）、
  `docs/reference/abi-v3.md`、`docs/guides/core-engineering.md`、`docs/reference/memory-map.md`。
- **Lumen**：<https://github.com/wynnmod/lumen>（commit `78558e1`，**无 LICENSE**）；
  `mods/sd_loader/loader.c:397-452`（mount 记录）、`core_main.c:1847-1920`（LIST.TXT）；
  `docs/02-plugin-arch/150-…`（四分类菜单）、`142-…`（Guarded Setting）。
- **CHDK**：<https://chdk.fandom.com/wiki/Prepare_your_SD_card>；
  [wrappers.c](https://github.com/mattkime/CHDK/blob/master/platform/generic/wrappers.c#L86-L89)；
  [loader/g11/main.c](https://github.com/mattkime/CHDK/blob/master/loader/g11/main.c)；
  [doc/2_installation.txt](https://github.com/mattkime/CHDK/blob/master/doc/2_installation.txt)。
- **NAJMAH**：<https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA>；
  `REDDIT_POST.md`、9 张截图（`out/others-ui/najmah/`）。
- **Muyky**：<https://github.com/Muyky/gx9-film-test>；`gx9_shelf.c:75`（胶卷筒）、
  `gx9_ldr.c:795`（swap 前 OSD 合成）。
- **GM-STORM1**：<https://github.com/JoshuaStorm/gm-storm1>；`q_menu.png`/`lut_editor.png`/
  `recipes_12_sheet.png`（`out/others-ui/gmstorm1/`）。
- **NOVA 上游**：<https://github.com/frxncyyy/nova>；本地 `repo/developer/src/menu.c:595`（`CHART[24][3]`）、
  `:1243`（分半绘制）、`repo/developer/src/ui.h`（设计系统）。

### 8.3 本地代码/日志（本文件的可执行部分）

- `port/gx9/navv52/navanav.c`：`1281`（`hook_io_begin`）、`1578`（boot guard）、`2144`（`nav_persist`）、
  `2176-2194`（look get/read）、`2201/2706`（页类型）、`2241`（`film_apply`）、`2264/2320`（film IO）、
  `2837-2839`（hook 日志）、`2945-2970`（`rbad`）、`3840`（`hook_swap_body`）、`4048-4058`（几何）、
  `4686`（boot 日志）、`4828`（rbad 日志）、`6055-6087`（seal）。
- `port/gx9/navv52/ui.c:154-156,293-303,402,714-733`；`looks_grid.c:53-89`；`osd_off.c:144`；`fuse.h:24-90`。
- `port/gx9/navv53/`（分半色卡：`looks_grid.c`、`swatch_split.h`、`README.md`、`cardluts/`）。
- `tools/`：`cube2novalut.py`、`mk_swatches_split.py`、`nlut2novalut.py`、`mk_lut_cards.py`。
- 真机日志：`out/hwlog-2026-12-13-navv52-film.log`（page=6、SET 未按）、
  `out/hwlog-2026-12-13-navv51-film.log`（page=7、filmpend=0）、
  `out/hwlog-2026-12-13-navv50-film.log`、`out/hwlog-2026-12-11-*`。
- 状态板/管线：`CURRENT.md`、`docs/LUT-PIPELINE.md`、`docs/KNOWN-ISSUES.md`、`docs/THIRD-PARTY.md`。

> **证据分级对照**：本文件 `[真机]` ≈ 报告的 A（/真机日志）；`[离线]` ≈ A 的源码/反汇编/脚本或 B；
> `[推断]` ≈ C；`[他述]` ≈ C/D。报告里的「A」不等于「上机」——A 只表示可复算。

---

## 9. 附：我们之前没注意到的（六份报告里新出现的，14 条）

> 这一节只列「读到之后我们说过『这个我们没记过』」的；已在 §3/§4 展开的只给一句。

1. **共用 104 B 跳板槽**：我们和 FuchaZ 的站点/落点几乎一一对应（`0x03E9F098` funnel、
   `0x03E9F0C8` OSD、`0x03E9F0E4` 键、`0x03E9F0EC` LUT、`0x04758020` UI relay）。
   我们报告里写「这台机器上没有别人写这两处」是**错的**（`read-fuchaz:45-70`，[离线]）。
2. **tick 回退守卫**：`p_ticks() < st.t0` 说明「遇到了后来的开机」；我们的守卫只从 `entry()` 开始，
   漏掉 entry 之前执行残留站点的窗口（`read-fuchaz:265-277`，[离线]）。
3. **`prevopen`**：上一趟菜单开着关机，是白屏/复位的**事前**判据；我们只有语义不同的 `stale`
   （`read-fuchaz:279-283`）。
4. **`rbad` 的误报陷阱**：审计「没装过的站点」会制造假坏点，比没有数更糟
   （`read-fuchaz:285-289`）。我们已按「只登记真装」实现，但文档之前没写这条纪律。
5. **`dsb sy` 不是 `dmb sy`**：固件 `dcache_clean` 以 `dmb` 结尾，显示走 uncached 别名，
   必须补完成屏障（`read-fuchaz:297-301`）。
6. **恒等表对 Cb/Cr 交换对称**：所以「恒等表能过」不证明轴序正确，必须用暖/冷非对称节点
   （`read-fuchaz:303-310`）。
7. **`parse_num` 分数前导零**：`0.0909` 被读成 `0.909`（10×），N=12 是第一个受害者
   （`read-fuchaz:569`）。
8. **`MUTE_MASK` 的 `0x8` 在组 B 是拨盘 2 负方向**：同一个位在两个组里含义不同
   （`read-fuchaz:321-325`）。
9. **`apst=-1` 是「上一趟没释放」的最强指纹**；`apu1` 不是 still 判据；`dAB` 不能判哪个 buffer 上屏
   （`read-fuchaz:507-511,541`）。
10. **`0x05EC0B4C`**：`0x1001`=live view、`0x3001`=playback；可替代 `SETTLE` 盲等
    （`read-fuchaz:350`；`read-novax9:212`）。
11. **Luminol 的「按键即重试」（已实现）与「挂载回调只置标记、uiTSK 心跳重试」（设计文档方向，未实现）**：
    前者把读卡推迟到用户按键，结构上消掉「首启只来一次」；后者是它写在 `sd-driver-speed-analysis.md` 的
    未来方案（`firstboot:42-80`；`read-luminol:107-125`）。
12. **4×4 Bayer 三档抖动 + 零直流偏置**：关档是精确恒等，STD/STRONG 才跨 ±1 LSB；V-Log 自动升
    STRONG（`read-luminol:505-596`）。
13. **NAJMAH 的 XPan 框线画到了黑边**：y=80/398 是按 864 算的；GX9 4:3 成像区只有 x 112..752
    （640 宽），正确应为 y 122..358（`read-others:174-177`）。
14. **「真缩略图」没人做**：机内只有三种替代——程序化胶卷筒（Muyky）、24 块 CC 色卡分半
    （NOVA，源码在 `repo/developer/src/menu.c:595/1243`）、离线烘焙样张（GM1，480×320 装不进
    608 KiB 槽）。最该做的是「分半」而不是解码 JPEG（`read-others:14,149-163`）。

---

## 10. 附：六份报告之间（以及报告与现状）的 9 处矛盾

> 写法：**矛盾 → 证据 → 现在按哪边执行**。这一节是为了防止后来者把旧结论当事实。

| # | 矛盾 | 证据 | 现在按哪边 |
|---|---|---|---|
| C1 | FuchaZ/`read-fuchaz` 说「触发由媒体 type 0/2 决定，冷启动走别的 type」；`firstboot` 说 0/2 = A:/B: 卷号，两个值都进钩子，**没有别的 type** | `read-fuchaz:182`；`firstboot:329-364`；FuchaZ 自己在 `PROGRESS3.md:2514-2546` 撤回了「拍一张」 | **按 firstboot**：`[desc+8]` 是卷号；冷启动不触发不能归因于 type；他本人已撤回操作结论 |
| C2 | `CURRENT.md` 写「`filmpend=0` 铁证：SET 仍在交换回调里同步读卡」；`set-path` 说 navv51 是 `page=7`（分支没到），navv52 已有 latch+task | `CURRENT.md:17`；`set-path:24-26,266-281`；`out/hwlog-2026-12-13-navv51-film.log`；`out/hwlog-2026-12-13-navv52-film.log`（`page=6` 但 `setpage/setbr=0`，SET 未按） | **按代码+日志**：`filmpend=0` 只能证明「没到分支」或「没按 SET」，**不能证明 SET 在读卡**；先补 `setpage/setbr` 再谈 |
| C3 | `read-luminol` §0/§2.6 说我们缺「按键重试/先自增/粘滞 safe_mode/错误码」；`firstboot` §7.1 说我们 `fuse.h` 已更严 | `read-luminol:17-19,209-224`；`firstboot:698-724`；`fuse.h:24-90` | **按 firstboot/fuse.h**：前三条已有且更保守；只缺「按键重试」（首启结构不同，不能直接照搬）和「错误码枚举」（可选） |
| C4 | Luminol 文档写「2×2 Bayer」「146.8 KiB S5L 表」；代码是 4×4、三档，堆占 299,584 B | `read-luminol:598-606`；`lut17.c:2172-2218`；`abi-v3.md:134` | **按代码**：4×4 / 292.6 KiB 堆；引用 Luminol 必须带 `292e96e` |
| C5 | novax9 install/get-started 说 flash「不可逆」；safety 说「可刷回原厂」，但没有配方 | `read-novax9:93-108,533-535` | **两条都不采信为事实**：只承认「拔卡=行为回原厂」；状态回原厂需要三步可执行验证 |
| C6 | novax9 说 fixfreeze「修好冻死」；测试者 2026-12-13 说「菜单仍然冻，拉伸还在」 | `read-novax9:229-236,516-518` | **按测试者**：fixfreeze 只解决 AF 半按冻死；菜单冻结/拉伸仍未解 |
| C7 | FuchaZ 硬规则禁 `0x83F79020`；他自己的 `PROGRESS` §18/§15.2 又用它做 auto-loader | `read-fuchaz:454-461` | **未决**：先当「高风险、需他书面确认」；不要单方面采用 |
| C8 | `read-fuchaz` 本地材料停在 `0020`/§31；远端已到 `0023`/§34 | `read-fuchaz:12-24` | **按远端 `0023`**；同步时要同时抓 `PROGRESS.md` 与 `patches/*/README.md` |
| C9 | 任务书/口头数字与实物漂移：novax9 27★ vs API 30★；现场 `lutf=923` vs 文件日志 `1164`；`96 films` vs 326 张表 | `read-novax9:26,169`；`set-path:281`；`read-novax9:550-552` | **引用带时间/口径**：星数带日期；日志按文件逐条；内容数字说明「菜单条/表数/LUT 数」 |

另外三处**不是矛盾但容易误读**：① `read-fuchaz` 说 FuchaZ 的选择读卡「在 hook_swap 调用树里」，
他的注释说「never in swap hook」——**按代码/静态链**，注释错（`set-path:235-240`）；② `read-luminol`
把 `loadmark/task_alive/uh_run` 说成 Luminol 的，实际是 NOVA 的（`read-luminol:21-29`）；
③ `read-others` 说 NAJMAH「移植了 NOVA 的 UI」，不是它自己设计（`read-others:59-68`）。

---

## English summary (for non-Chinese contributors)

This document distils six 2026-12-13 studies of the GX9 ecosystem into rules we can execute.

**The consensus of every implementation we could read:** selection only changes RAM; the apply step
copies a prepared table from RAM into the firmware's LUT section; **no SD-card I/O in the display
exchange callback** (reads, writes, even log writes); when the camera changes live-view geometry
(864×480 ↔ 1280×720), yield the display first and redraw after it settles. Fail closed, but adopt your
own leftovers instead of refusing them.

**Where we stand.** Our navv52 already contains the page-type SET branch, RAM-only look lookup, the
GX9S payload trailer check, `rbad` read-back, `apfix`, the keycap hint bar, the navv53 split swatches
and an NLUT converter — do not redo them. Still open: first-boot no-load (the hook gets exactly one
mount event; keys cannot retry it), the film-page SET reset (the latest navv52 log never pressed SET,
so `filmpend=0` is not proof of card I/O), 1280×720 geometry, mixed-language packs, and 33³.

**Highest-value work tonight:** (1) yield the exchange for a few frames on geometry change;
(2) make the hook side structurally unable to take the card, moving hook logs into a RAM ring;
(3) a tick-regression guard as the first statement of `hook_swap`; (4) `prevopen=`; (5) the four
boot counters `lstries/lsopen/lsbytes/lsret`; (6) `dsb sy` after `dcache_clean`; (7) an asymmetric
Cb/Cr regression test; (8) an 8.3 filename build gate.

**What nobody has solved:** novax9's AF stretch, menu freeze and 2 s banding; Luminol's post-init
crash window; FuchaZ's 33³ and pixel oracle; Lumen's anti-brick loop. Do not treat "they fixed it"
as evidence.

**Licences:** NOVA, this project, FuchaZ and novax9 are MIT + Commons Clause (no selling). Luminol is
MIT (code may be reused with its copyright notice). Lumen has **no LICENSE** — ideas only. NAJMAH's
CC0 declaration is incompatible with the NOVA code it bundles. When talking to other projects, bring
one of our own hardware findings, and never label their result as verified until we reproduce it.

**Sources:** the six reports under `reports/` (FuchaZ, novax9, Luminol+Lumen, other GX9 UIs, the
select→apply timing study, and the first-boot study), plus the URLs and `file:line` references in §8.
