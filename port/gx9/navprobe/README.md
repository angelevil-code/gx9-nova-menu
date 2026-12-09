# navprobe — GX9 只读菜单内存探针（+ 可选 My Menu 实验）

> 产物：`out/GX9LDR_NAVPROBE.BIN`（GXLD，11,316 B，入口 `0x00A13009`，Thumb）
> 构建：`sh port/gx9/navprobe/build_navprobe.sh`（约 1 分钟，全部离线）
> 解析：`python port/gx9/navprobe/parse_dump.py NOVAHOLD.LOG`
> 证据：`port/gx9/navprobe/out/build-info.txt`、`navprobe.disasm.txt`、`navprobe.readelf.txt`、
> `navprobe-unicorn.log`（用真机 RAM dump 当"相机内存"跑出来的完整日志）

本目录是**纯新增**产物。`navv2/`、`navv3/`、`navv4/`、`navv5/`、`novahold/`、`novanav/`、
`hookdraw/`、`repo/` 全部是只读输入。`build_navprobe.sh` 在出包前后各校验一次：

* **硬门禁（任一变化即拒绝出包）**：7 个已发布 BIN 的 sha256、`repo/`（388 个文件，本载荷的头文件来源）；
* **快照 + 报告**：另外 7 个 payload 目录（533 个文件）的路径/大小/mtime 会被快照，构建期间任何变化
  都会**打印 diff 并记进 `build-info.txt` 的 `concurrent_edits=`**，但不阻断——2026-12-09 17:29–17:35
  有另一个会话在改 `navv4/navanav.c`、`navv4/build_navv4.sh`、`navv5/build_navv5.sh`，而本 payload
  一个文件都不读它们。这个"不阻断"只适用于那几个目录，**7 个 BIN 与 `repo/` 没有逃生门**。

---

## 1. 它来解决什么

`reports/property-channel-2026-12-09.md` 把相机"原生设置通道"静态挖到了只剩一个未知量：
**GX9 侧那个 GX80 菜单全局块（G_BLOCK）的地址**。其余每一条都可以用一次只读上机采样钉死：

| # | 静态结论 | 探针怎么确认 |
|---|---|---|
| C2 | 运行期菜单块 `0x05EB0000` 是 ROM 模板 `0x0472E69C`（167,292 B = `0x28D7C`）的**整块 memcpy** | dump 九块内存，**自己**按 `addr-0x05EB0000` 与模板逐字节比对 |
| C2 | 页表 `0x05EB0800` / `0x05EB2000` 与模板 1024/1024 相同 | 同时打印"探针算的 cmp"和"解析脚本自己算的 cmp"，两者必须一致 |
| C2 | 值表 `0x05EB23C0` 是 22 行 `{u16 id, u16 flags, u32 ptr}`，`0xFFFF` 终止，选中行 `flags==0x0102` | 解析脚本解出 22 行、flags 分布与选中 id |
| C4 | 设置镜像基址孪生 `0x06137C90` | dump 0x40 字节 |
| C3 | **G_BLOCK 地址未知** | 在 `0x05E00000..0x06400000` 按 4 字节步进找 `{page 0, item<0x200, value, level 0..3, table->0x05EBxxxx}`，最多记 16 个 |

另外 2026-12-09 的菜单建模交接要求补四块只读窗口（页注册表 A/B、页 0 表、**My Menu 空槽区**），
以及一个**默认关闭**的写入实验：把 `i.Dynamic` 那一行写进空的 My Menu 槽，看相机自己的 My Menu
会不会出现 "Dynamic"。

---

## 2. dump 哪些区，为什么是这些长度

| 名字 | 地址 | 长度 | 为什么 |
|---|---|---|---|
| `menu` | `0x05EB0000` | `0x1000` | 块头（活状态 + 两个函数指针）+ 页 0 行表（`+0x800`） |
| `pgt2` | `0x05EB2000` | `0x0400` | 页 9 的行表；行里的 `sub` 指向 `0x05EB1F80` |
| `vtab` | `0x05EB23C0` | `0x0200` | 图像质量 22 行值表 + 终止符 + 下一张表 |
| `subt` | `0x05EB1F80` | `0x0100` | `+0x2000` 那些行指向的子表 |
| `regA` | `0x05EB0530` | `0x0080` | 页注册表 A（11 页） |
| `regB` | `0x05EB0590` | `0x0060` | 页注册表 B（8 页） |
| `pt0e` | `0x05EB08E0` | `0x0200` | 菜单模型说的页 0 表（32 行） |
| `mymenu` | `0x05EB9660` | `0x0100` | 页 `0x15`：23 个全零槽 + `{id=0xF7,state=4,type=1,sub=0}` + `0xFFFF` |
| `mirror` | `0x06137C90` | `0x0040` | C4 的设置镜像基址孪生（**不属于**那次 memcpy，所以不与模板比） |

九块合计 `0x1AE0` = 6,880 B；日志里每行 32 字节十六进制，共 215 行 `[hex]`。

**块头是活状态**（page/item/value/level 和两个 Thumb 函数指针），真机 dump 里它和模板差 56 个字节
（`+0x7C/+0x80/+0x88..0x8F`、`+0x4DC..0x52F`），所以判定"菜单块与模板一致"时**只看**
pt0/pt1/vtab/subt 这四块，块头只报告不判定。

---

## 3. G_BLOCK 候选规则（这就是本轮的关键启发式）

GX80 的菜单全局块是 `{u8 page@+0, u16 item@+2, u16 value@+4, u8 level@+0xa, u32 table@+0xc}`，
0x28 字节被 `natmenu` 整块保存/恢复。探针按同一个形状找 GX9 的孪生：

```
u16 @+0x00 == 0                      page == 0（严格读法：page 字节和它的填充字节都是 0）
u16 @+0x02 <  0x200                  item
u8  @+0x0A <= 3                      level
u32 @+0x0C in [0x05EB0000,0x05EC0000)  table -> "0x05EBxxxx"
```

三点必须说清：

1. **为什么 page 用 u16 而不是 u8。** 用 u8 的宽松读法，光那 320 KiB 菜单 dump 里就有 **1392** 个命中
   （块里到处是 `{u16 0000, u16 item, ...}` 的行），命中表立刻失去意义；u16 严格读法在同一段里只有 4 个。
2. **为什么 table 窗口是 `0x05EBxxxx` 而不是整个 0x05EB0000..0x05F00000。** 后者会把命中数推到 **3200**
   （块自己的子表指针落在 0x05ECxxxx），同样退化成噪声。`0x05EBxxxx` 正好是 GX80 `page_table(0)` 那种
   "页表区里的一个行地址"，也是交接里写的 `0x05EBxxxx`。放宽读法的命中数仍会记录在 `wide=` 里，
   所以"0 命中"也能被解释。
3. **扫描顺序不是升序。** 五个不相交段，先扫 `0x06130000..0x06140000` —— GX80 的 G_BLOCK 就在它
   settings mirror 基址上方 `0x2CB8`，套到 GX9 的 `0x06137C90` 上得到 `0x0613A948`，正好落在这段里；
   菜单块 `0x05EB0000..0x05F00000` **最后**扫，因为它本来就被整块 dump（再在前面占掉 16 个明细位没有意义，
   段内明细还有 4 个上限）。

`0x05E00000..0x06400000` 一共 6 MiB，步进 4，命中数全记，明细最多 16 个。

---

## 4. My Menu 实验（`INJECT`，默认 0）

页 `0x15` = `0x05EB9660` 里有 23 个全零空槽（`NM_MY_MAX` 正好 23），行状态更新器 `0x0413CACE`
**拒绝写 `state==0` 的行**，所以固件永远不会自己碰这些槽。

`INJECT=1` 时，采样结束后：

1. 读 `0x05EB9660` 前 8 字节 → 存在我们自己的 RAM 缓冲（`inj_pre`）；
2. 读页 0 第 9 行 `0x05EB0928` 的 `sub` 字段（`+4`，这是 `i.Dynamic` 自己的值表指针，真机上是 `0x05EB5240`）；
3. 写 8 字节 `{id=0x0019, state=0x04, type=0x01, sub=<第 2 步读到的>}`；
4. `dcache_clean(0x05EB9660, 8)`（`0x0432688C`，ARM 模式偶数地址）；
5. 回读 8 字节并写日志；再把整个 0x100 字节**再 dump 一次**（`name=mymenu_post`）。

写之前三道闸，任一不过就**一个字节都不写**、只记 `[inject] refuse=0xNN reason=...`：

| 闸 | 条件 | 拒绝码 |
|---|---|---|
| 1 | 槽的前 8 字节必须仍是全零 | `0x41` |
| 2 | 读到的 `sub` 必须落在 `[0x05EB0000, 0x05EB0000+0x28D7C)` | `0x42` |
| 3 | 前 8 字节必须仍等于闸 1 读到的值（期间没人/没我们自己改过） | `0x43` |

`REVERT=1`（默认）在**所有退出路径**上都会尝试把 `inj_pre` 写回 + `dcache_clean` + 回读校验；
只在"这 8 字节仍是我们写的那 8 字节"时才写回（别把别人的行盖掉），日志记 `revert=ok|fail|skipped`。
`REVERT=0` 是实验本身要的：那一行留到关机为止（断电后开机，`0x03E80100` 的记录 0 会把
`0x0472E69C` 整块重拷回 `0x05EB0000`）。

**要看到效果**：`INJECT=1 REVERT=0` → 开机后进相机自己的 MENU → My Menu → 看有没有 "Dynamic"。

---

## 5. 日志格式（脚本可解析；`parse_dump.py` 就是按这份语法写的）

```
[probe] navprobe=1 v=2 gxld=XXXXXXXX
[probe] when=entry verdict=DUMPMENU|SKIP patched=0 hooked=0 t0=<ms>
[probe] cfg=<n> cfgfile=0|1|2 probe=<n> dumpmenu=<n> hookreq=<n> hook=0 draw=<n> intact=<n>
        repair=<n> frames=<n> hold=<n>
[probe] settle=<ms> samples=<n> sample_ms=<ms> inject=<0|1> revert=<0|1> why=0xNN
[probe] addr_menu=05EB0000/00001000          （另有 addr_pgt2/addr_vtab/addr_subt/addr_rega/
[probe] addr_mirror=06137C90/00000040         addr_regb/addr_pt0e/addr_mymenu/addr_mirror/addr_tpl）
[probe] scan lo=05E00000 hi=06400000 step=4 segs=5 levelmax=3 itemmax=0200
[probe] layout page=0x00 item=0x02 value=0x04 level=0x0A table=0x0C save=0028 menu_len=00028D7C

[probe] sample=1 t=3000
[probe] rgn menu=05EB0000 len=00001000 fnv=XXXXXXXX diff=0      （9 行：8 块 + mirror）
[probe] cmp 05EB0000 vs tpl: same=1014 diff=10 len=00000400     （3 行）
[probe] matches=5 detail=5 wide=3200

[probe] block=05EB0000 len=00001000 name=menu                   （一块一行，紧跟它的 hex）
[hex] 05EB0000: <32 字节>                                        （每行 32 字节）
[probe] match addr=05E12345 page=0000 item=0102 value=0003 level=2 table=05EB1F80
[hex] 05E12345: <0x28 = 40 字节>                                  （match 行是一行 40 字节）
[inject] pre=05EB9660: 00 00 00 00 00 00 00 00
[inject] sub_src=05EB0928 sub=05EB5240
[inject] wrote=19 00 04 01 40 52 EB 05 readback=19 00 04 01 40 52 EB 05 match=1
[inject] revert=ok readback=00 00 00 00 00 00 00 00
[probe] samples_done=3 cut=0 patched=0 hooks=0
[probe] total_matches=5 detail=5 wide=3200 m1=5 m2=5 m3=5
[probe] ovf=0 logfail=0 flushes=5 why=0x00
[probe] log=a:\NOVAHOLD.LOG bytes=<N>
[probe] done=1
```

`fnv` 是 FNV-1a 32（解析脚本会用它验证 hex 没抄错），`diff` 是**与第 1 个采样**相比改了几个字节
（第 1 个采样自己是 0）。整个日志约 **29.8 KiB**（`LOGBUF` 45 KiB，溢出会记 `ovf=1`）。

写盘是 5 次 truncate-write（PAYLOAD-RULES 8）：头 → 每个采样（在 6 MiB 扫描**之前**）→ 最后的整份 dump。
所以即使扫描中途相机重启，卡上也留着已经采完的部分。

---

## 6. 安全边界

**只读（INJECT=0 时逐字节只读）**

* 本镜像**只链接了一个**写相机内存的函数 `probe_store32`（4 字节，`str r1,[r0]`），它只被
  `inject_apply()` / `inject_revert()` 各调用 2 次；`check_navprobe.py` 的 B1/B2/B4 把这件事钉死。
* `inject_apply()` 的第一句就是 `if (!cfg.inject) return;`，`INJECT=0` 时那条写路径根本进不去。
* `test_navprobe_unicorn.py` 用 unicorn 的**写钩子**罩住整个 `0x03E00000..0x0A000000`：
  INJECT=0 全程 **0 次写**；INJECT=1 恰好 **4 次 32 位写，全部在 `0x05EB9660..+7`**（写入 2 + 还原 2）。
* 平台层 `probe_plat.c` 只实现 `p_peek*/p_file_*`，**没有** `p_poke*/p_code_patch/p_call/p_ui_call/
  p_scratch/p_lease`（静态检查 C1 逐个断言符号不在镜像里）。

**不接管屏幕**：`0x0480A442`（swap 漏斗）、`0x03E9F098`（near stub 槽）、`0x03E9F0C8`（OSDOFF 跳板）
**三个常量都不在镜像里**（C2），运行时也不读它们（unicorn 读钩子 0 次）。屏幕保持原样。

**fail-closed**：每个循环都有界；每个失败都只是一行日志然后走释放路径（`inject_revert()` → footer → return），
没有任何会等相机的循环。`HOLD` 是**时间预算**（默认 8000 ms，另外硬顶 30 s），`SETTLE` 被夹到 `HOLD/2`，
到点就不再采下一个样本（`cut=1`）。

**唯一的真实风险**：6 MiB 扫描读到未映射页会 data abort → 相机重启（无写、无损坏）。
证据见报告第 6 节：`0x05EB0000..0x05F00000` 有 320 KiB 整段真机 dump，
`0x0612B000/0x0613B000/0x061FDC00/0x0634FC00` 等有真机读回，但 `0x05E00000..0x05EB0000`、
`0x05F00000..0x0612B000`、`0x06351000..0x06400000` 没有逐页证据。
想稳妥就先收窄 `SCANLO/SCANHI`（例如只扫 `0x06130000..0x06140000`）。

---

## 7. 测试（全部离线）

| 套件 | 条数 | 跑什么 |
|---|---|---|
| `check_navprobe.py` | **56** | 静态：GXLD/入口/`_end`/`.data`；"只有一个写助手、只被两个注入函数调用"；禁止符号；显示路径常量缺席；探针地址真的被 materialise；日志 token；8.3 文件名；栈预算 |
| `test_navprobe_unicorn.py` | **70** | 真二进制 + 真固件字节 + 真机 RAM dump：九块逐字节、cmp 1024/1024、值表 22 行、候选与 Python 参照一致、**写审计**、三道闸、HOLD 预算、窄扫描、确定性、卡包 13 个键 |
| `test_parse_dump.py` | **57** | 用 ROM 模板造日志：还原/比对/值表/候选/注入/pre-post 差分/revert；六类损坏（翻字节、假 cmp、截断、模板真不同、错 id、post 多改）都能被抓到 |
| 合计 | **183** | 0 failed |

`build_navprobe.sh` 依次跑这三套，并在前后各校验一次受保护清单与 7 个已发布 BIN。

---

## 8. 目录里有什么

```
port/gx9/navprobe/
  navprobe.c            载荷本体（dump + 扫描 + 可选的 My Menu 实验）
  probe.h               每一个地址/长度/规则常量，带出处
  probe_plat.c          只读平台层（+ 唯一那个名为 probe_store32 的写助手）
  plat_gx9.h            navv5 的同一份平台头，逐字节相同（构建里 sha256 校验）
  navprobe.ld           ENTRY(entry) + INCLUDE ../nova_payload_gx9.ld（共享布局，只读输入）
  build_navprobe.sh     一条命令构建 + 全部门禁
  check_navprobe.py     静态契约（56 条）
  test_navprobe_unicorn.py  真二进制离线跑（70 条）
  parse_dump.py         日志解析器（CLI + 库）
  test_parse_dump.py    解析器自测（57 条）
  card/GX9卡-菜单探针/   给操作员的卡包（NOVAHOLD.CFG + 怎么用.txt）
  out/                  构建产物与证据（elf/bin/disasm/readelf/su/selftest 日志）
```

---

## 9. 一句话操作

```
卡根：GX9LDR.BIN(=out/GX9LDR_NAVPROBE.BIN) + NOVAHOLD.CFG(本目录那份) + NOVALANG.BIN
开机 → 等 5 秒 → 关机 → 取卡 → python port/gx9/navprobe/parse_dump.py NOVAHOLD.LOG
```

先把 `INJECT=0` 跑通、把 `MENU BLOCK: CONSISTENT` 和候选列表拿到手；确认无误后再单独飞一次
`INJECT=1 REVERT=0` 去看 My Menu。**两次不要合并**：只读那次是后面所有结论的基线。
