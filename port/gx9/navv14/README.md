# navv14 = navv13 + 页 0 回读修复（row3-fix）+ 红队 P0/P1 处置

> 2026-12-09 · 纯离线（只读固件镜像 / RAM dump；不连相机、不写固件/卡）
> 产物：`port/gx9/navv14/` · `out/GX9LDR_NAVV14.BIN`（封尾） · `out/NOVALANG_NAVV14.BIN`
> 报告：`reports/navv14-2026-12-09.md`

---

## 0. 一句话

**navv13 的全部能力都在**（实时 3D LUT、UI 任务队列 UIQ、SMP 发布、自校验、P0 修复），
再加三组改动：**A** 页 0 四行的回读判据修正（row3-fix）、**B** 红队 P0-1（664 B 设置块侧写审计）
与 P0-2（真实固件测试不再吞 UcError）、**C** 红队 P1（生成器 "0" 标签、像素守卫重试、
打包顺序断言撤回）。

除这些之外，**其余文件与 navv13 逐字节相同**；`test_navv14_row3.py` 用 diff 断言行数范围
（65 个 hunk，逐文件 pin 了 hunk 数 / 增删行数 / hunk 位置 / 整份 unified diff 的 sha256，
且每个文件的 diff 只能归属于它对应的改动项）。

## 1. A 组：row3-fix 的六条语义（移植，不是 apply）

补丁 `out/row3-fix/page0_live_readback.patch` 只对 navv11 干净应用；navv13 的 `page0_live.c`
带 navv12 的 UIQ core/job/wrapper 拆分，**文本上无法 apply**（测试里用 navv13 的字节跑
`git apply --check`，必须失败）。所以按语义手搬到 navv13 上：

| # | 语义 | 落地 |
|---|---|---|
| R1 | `0x07` 判据 = `eep+0x6A`（`0x03EAF06A`）；`mirror+0x38F2` 改名 `eff=` 只作信息 | `p0_read_store()` / `p0_read_eff()` |
| R2 | `0x36` 判据 = `eep+0x84` bit19（`0x03EAF084`，位抽取） | 同上 |
| R3 | `0x1A` 单发 `ok=0 why=monotonic` + 提示 "Clear ISO limit first"；CFG `L1A2STEP=0/1`，为 1 时先 **`p_poke8(0x0613B717, 0x2B)`（单字节，奇地址）** 再提交，双份副本（`mirror+0x3A87` 与 `eep+0x1FF`）都对才算 PASS | `p0_commit_core()` |
| R4 | `0x1A` 的 `0x08` 显示 **AUTO**（`P0_IDX_AUTO = -2`），仍可编辑；`0x0008` **不进**值表 | `p0_idx_of()` · `ui.c value_of(row,it)` · `page0_page.c P0_H_AUTO` |
| R5 | `0x7C` 判据 = `eep+0x88` bit9（`0x03EAF088`）；忽略 `mirror+0x3910` bit9（`eff=`） | `p0_read_store()` / `p0_read_eff()` |
| R6 | `navanav.c` 的 CFG 解析/锁存、`p0_2step=` 日志字段、toast；`check_navv14.py` 同步 | `cfgp` 段 + `log_emit` |

两处与补丁的**有意差异**（都在报告里写清）：

1. `P0_WHY_MONOTONIC = 5u`（补丁是 4）：navv12 已占用 4 = `P0_WHY_UITIMEOUT`。
2. navv13 的 UIQ 超时路径（`p0_commit` 的 `why=uitimeout`）也要跟着 `ev_put_wr()` 的新参数走，
   并且 `p0_idx` 改用 `p0_idx_of()`（否则 0x1A 超时后显示 `?` 而不是 AUTO）。

## 2. B 组：红队 P0-1 —— 664 B 设置块会被一次提交整块回灌

固件的一次 level-2 提交不只写一个字段：case body 把 **`0x03EAF000..+0x664`** 整块重新灌进
RAM 镜像 **`0x0613B518`**，所以**一个 item 会静默改掉别的 item**。实测（真实 dispatcher）：

```
0x007B=1  -> 0x0613B618 20->21, 0x0613B63D 00->01, 0x03EAF1C5 00->01   (eep 1 + mirror 9)
0x002A=1  -> 0x0613B615 00->80, 0x03EAF085 8D->8F ...                  (eep 7 + mirror 14)
```

本版加的机制（`eep_audit.c/h`）：

* `p0_call()`/`p9_call()` 里 **调用前后各快照两块 0x664**（eep 与 mirror 各 664 B，共 2×664），
  diff 出被改动的字节；**计数是精确的**，日志里最多列 16 项：
  `p9side=<count> 03EAF1C5:00:01;0613B618:20:21;...`
* 提交后**重读本页所有其它行**（`p0_rescan_except` / `p9_rescan_except`），把"别的行也变了"
  记成 `p0x=` / `p9x=`；非 0 时 hint 行提示 **"Other rows changed: reboot"**（只有断电才能复原
  RAM 镜像）。
* 审计在 `p0_call`/`p9_call` 里，所以 **level-1 打开、UIQ=1 的 job 路径也覆盖**；
  `REAL=0` / `P9REAL=0` 时一次调用都没有，日志也不多一个字段。

## 3. B 组：红队 P0-2 —— 真实固件测试不再吞 UcError

`test_navv11_real.py` 的 `Fw.run()` 把 `UcError` 当返回值，于是"16/16 端到端闭环"不成立。
navv14 的 `test_navv14_real.py` 重写：

* `Fw.run()` **抛 `FwAbort(pc, fault)`**，绝不返回状态串；每次调用一个全新的机器。
* 映射两个 MMIO 页（`0x10000000`、`0x7C015000`）后重跑，逐条记录 **COMPLETED / ABORT(最后一条
  指令)**。
* 实测（本机、本镜像、本 dump）：**不映射 MMIO → 16/16 abort**；**映射后 → 8/16 跑完，
  8/16 仍 abort（0x00020948 / 0x041B4CBC）**；8 个跑完的 **8/8 回读一致**。
  **"16 写"这个数字撤回**；"闭环"只在"跑完 且 回读一致"时才算。

## 4. C 组：红队 P1

* **"0" 标签**：`gen_fields.py` 的 nm_values 解析把裸哨兵 `0` 当字符串，`0x07 Stabilizer` 因此
  带着 5 个全 `"0"` 的标签（页 0/页 9 各一处）。修法：哨兵 = "这个值没有名字" → **整行的名字表
  丢掉**，UI 回退到真代码（`0x0001`…）；`page0_fields.h` / `page9_fields.h` 已重新生成。
  `0x07` 的行 state=2（相机自己灰显）仍是**可写行**——level-2 真的会存（R1 已证），这一点在报告里
  单独说明，不隐藏。
* **像素守卫只采样一次**：`front_looks_like_pixels()` 现在由 `pix_guard()` 每 **200 ms** 重试、
  最长 **15 s**；拒绝时日志打 `pix=zero=… ones=… alpha_ok=… uniform=… tries=…`（干净飞行不多一个
  字段，保持与 navv13 的日志等价）。
* **`test_lut3d_pack.py` 的 "727/729" 断言撤回**：它拿**打包后的 729×4** 去比**打包前的 729×3**，
  是稻草人（对任何打包器都成立）。现在只断言站得住的：与 NOVA 自己的 packer **逐字节相同**、
  槽序是 729 格的**排列**、恒等表能按自己的序还原、以及第三方轴主序**与 cube.c:87 的
  `node_rgb()` 是同一网格序**（也就是说"顺序不同"从来没被证明）。README 不再保留那句话。

## 5. 构建 / 测试

```sh
sh port/gx9/navv14/build_navv14.sh            # 一条命令：编译→链接→封尾→自检→测试→出卡
```

| 套件 | 断言 |
|---|---|
| `check_navv14.py`（ELF/BIN 静态检查 + 源码 pin） | 117 |
| `test_lut3d_pack.py`（packer 对 NOVA 自己的 packer） | 39 |
| `test_lut3d_hook.py`（钩/跳板/释放） | 91 |
| `test_navv14_row3.py`（固件字节 + unicorn + **diff 闸门**） | 251 |
| `test_navv14_side.py`（P0-1：真实侧写 → 审计如实记录） | 40 |
| `test_navv14_real.py`（P0-2：真实 dispatcher，abort 计数） | 19 |
| `test_navv14_lut.py`（整载荷 LUT 场景） | 56 |
| `test_navv14_equiv.py`（navv14 vs navv13：帧/日志/补丁字/写审计） | 87 |
| navv12 / navv11 release guards | 见各自输出 |

`git apply --check` 用 navv13 的字节必须失败（证明文本移植不可能），用 navv11 的字节必须成功。

## 6. 两张卡（桌面）

| 卡 | CFG |
|---|---|
| `GX9卡-navv14-全功能` | `OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1 UIHOOK=1 UIQ=1 LUTHOOK=1`（+ `L1A2STEP=0`） |
| `GX9卡-navv14-LUT探针` | 同一份 BIN + `LUTPROBE=1 LUTHOOK=0` + `UIHOOK=0 UIQ=0`（只读，第一次真机先跑它） |

CFG 都过 `python port/gx9/check_card_cfg.py`（新键 `L1A2STEP` 已收录到该检查器的范围表）。
CFG ≤ 512 B（390 / 399 B），否则固件会静默截断。

## 7. 日志新增字段

```
real=1 ... p0l1=N p0_2step=0|1        # R6
p9side=<count> <addr:old:new;...>      # P0-1：最近一次调用改动了 664 B 块里的哪些字节（最多 16 项）
p9x=<n> p0x=<n>                        # P0-1：页 9 / 页 0 有几行"别的行也变了"
p0wr id=XXXX v=YYYY back=ZZZZ [eff=EEEE] [e2=FFFF] ok=0/1 [why=gate|back|uitimeout|monotonic|range]
p0rd id=XXXX v=YYYY idx=-2             # -2 = AUTO
pix=zero=… ones=… alpha_ok=… uniform=… tries=…   # 只在像素守卫拒绝时出现
```

## 8. 未证 / 边界

* **真机没跑过**：所有结论来自固件字节、RAM dump 和 unicorn。
* `L1A2STEP=1` 的 `0x2B` 特殊码在真机上的副作用**未证**（离线只证明固件会存它，且单字节写不会
  碰 `mirror+0x3A88`）。
* `0x7C` 仍然 `sub=0`：R5 只让**读**变真，SET 仍开相机原生屏（要可提交需要另证一条绕过
  `0x0413C810` 的路径）。
* P0-1 的 "33–35 B 非原值" 是红队在**真机 dump** 上量的；我们在模拟器里量到的是 **10 B（0x007B）/
  21 B（0x002A）**（eep+mirror 合计），数字不同是因为模拟器在 UI 收尾处就 abort（P0-2 同源）。
  机制与字节是同一批，报告里分开写。
* `UIHOOK=1/UIQ=1`（全功能卡默认开）在真机 UI 任务里跑 level-2 仍未证。
