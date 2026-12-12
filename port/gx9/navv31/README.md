# navv28 — AWAY：LUT 直通（钩子装着、LUT 生效、我们的界面不占屏）

> 2026-12-12 · 交付目录 `port/gx9/navv28/` · 发布物 `out/GX9LDR_NAVV28.BIN`
> （268 616 B，sha256 `3d3e56aa…3f67`）
> 基线：**navv26**（`out/GX9LDR_NAVV26.BIN`，sha256 `3c1df6ae…37f2`）**整目录复制**而来，
> 只改一个文件 `navanav.c`（受检的 65 个源文件里其余 64 个与 navv26 逐字节相同，含两个链接脚本
> 与 `gen_fields.py`；`check_navv28.py` B 段逐条证明）。
> **navv2..navv26 一个字节都没有改**：构建对 `port/gx9/navv2..navv26`、`novahold`、`novanav`、
> `hookdraw`、`repo/` 做前后 manifest 校验，对 30 个已发布 BIN 做前后 sha256 校验。
> 真机未跑：全部结论来自真固件字节 + unicorn；未证项见 `reports/navv28-2026-12-12.md` §7。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| AWAY 是什么？ | **钩子装着、LUT 生效、我们的界面不占屏**。相机自己的实时取景正常上屏，所以固件按 section 里的 3D LUT 算出来的画面，用户**第一次能看见**。 |
| 为什么以前看不见？ | 所有旧载荷都会"抢屏"：`hook_swap()` 把交换索引原样写回，固件那一帧永远不上屏（`reports/lut-jpeg-test-2026-12-12.md` §0 第 1 条）。 |
| `AWAY=0` 与 navv26 等价吗？ | **逐字节等价**（帧 / 日志 / 站点字 / store audit / 卡文件 / I/O 计数），14 个场景；`test_navv28_equiv.py` **181 条**。 |
| `AWAY=1` 下 LUT 钩子还被调用吗？ | **离线证据：是**。`AWAY=1` 且 60 帧全部放行（`apass=60 asupp=0 suppressed=0 eglw=0`、`eglSwapBuffers=60`）之后，从**真实的**被补丁站点 `0x0403F31E` 执行 → relay 被进入（`lutf 0→1`）并写 section（`apbl=1`，`flags=0x07 mode=7`）。 |
| 怎么进菜单？ | **点一下 Fn2**（按下再松开）= 进菜单（这时才抢屏）；**再点一下** = 回取景。**按住 2 秒** = 退出载荷（唯一释放路径）。 |
| 不抑制帧时我们还做什么？ | 只读一次键字、可选画一个 2×2 标记（`AWAYDOT=1`，默认关）。**不合成、不冻结、不改索引、不 drain GPU**。 |
| OSD 平面？ | **故意不碰**（`osdskip=1`）：AWAY 下 `OSDOFF` 被跳过。这同时回答"LUT 是否依赖关 OSD"。 |
| 断言总数？ | 构建时 **500 条**新断言（静态 188 + 等价 181 + AWAY 131）；另有 navv19..navv26 的 **20 个套件、2000+ 条**（16 个祖辈 + navv26 的 4 个）原文件未改跑在本 BIN 上，全过。 |
| 上机一句话？ | 插 `GX9卡-LUT直通`：取景画面应当**整幅反相**（负片）；换 `GX9卡-LUT直通-无LUT`：**完全正常**。两张卡必须明显不同。 |

---

## 1. AWAY 是什么、为什么它是这个项目的初心

每一版载荷（直到 navv26）都用同一招占屏：把 swap funnel 的交换索引写回同一个值，固件以为
换过了，其实没有 —— 屏幕上是**我们画的那一页**，相机自己的帧被冻住了。

而 3D LUT 是**写进固件显示链的 section**（两个 apply 站点 `0x0403F31E` / `0x0403F7B6`，我们
的 relay 在每次固件 apply 时把 729 个节点写回去）。两者叠在一起的结果非常讽刺：

> 我们**替固件把表写好了**，又**让固件画的那一帧不上屏**。
> 于是"实时 LUT"在取景画面上永远不可观测。

`AWAY=1` 就是把这个矛盾拆掉：

- **钩子照样装着**（swap 站点、两个 LUT apply 站点、跳板）—— 装钩子是 Fn2 能到达我们、以及
  relay 能在每次 apply 时写 section 的唯一方式；
- **每一帧都放行**：`hook_swap()` 在 pass 状态直接返回 0，跳板重放被替换的两条指令、funnel 继续，
  这一次交换**真的发生**（`eglSwapBuffers`/submit 真的被调用、扫描记录索引真的前进）；
- **我们一个像素都不画**：不合成、不 band 渲染、不冻帧、不改索引；
- **LUT 在装机时一次性武装**：`LUTHOOK=1` + 卡上有合法的 `NOVALUT.BIN` 时，安装阶段调用
  `lut3d_menu_apply(1, 1)`（和 Looks 页确认"ON + Card file"走的是同一条路径），两个已知 section
  立刻变成 `flags=0x07 / value=0 / mode=7` + 729 节点 + 我们的签名；
- **OSD 平面故意不碰**：`OSDOFF` 在 AWAY 下被跳过（日志 `osdskip=1`）。

## 2. 怎么用（卡 + CFG）

### 2.1 两张卡（桌面，直接拷到 SD 卡根目录）

| 卡 | CFG | 应该看到什么 |
|---|---|---|
| `GX9卡-LUT直通` | `AWAY=1 LUTHOOK=1 LUTSTR=4 REAL=0` + 反相 `NOVALUT.BIN` | 取景画面**整幅反相**（白纸变黑、黑字变白），颜色不动；相机 OSD 照常 |
| `GX9卡-LUT直通-无LUT` | `AWAY=1 LUTHOOK=0`（其余逐字节相同） | 取景画面**完全正常**；不写任何 section 字节，`NOVALUT.BIN` 从不打开 |

两张卡各 5 个文件：`GX9LDR.BIN`（= `out/GX9LDR_NAVV28.BIN`）、`NOVAHOLD.CFG`、`NOVALUT.BIN`
（反相表，2948 B）、`NOVALANG.BIN`（navv19 的语言包，75008 B）、`怎么做.txt`。

### 2.2 CFG 键（navv28 新增三个，默认全关）

| 键 | 默认 | 说明 |
|---|---|---|
| `AWAY` | `0` | `1` = LUT 直通模式。`0` = navv26，逐字节等价 |
| `AWAYKEY` | `0`（= 自动） | Fn2 切换掩码。`0` 表示自动取 `KEY_BACK & ~KEY_AFAE`：硬件卡上 `KEY_BACK=0x480`、`KEY_AFAE=0x400` ⇒ **0x80**，这样"快门半按/AE-LOCK（0x400）"永远不会误开菜单 |
| `AWAYDOT` | `0` | `1` = 在下一帧会被扫描的缓冲区右上角画一个 2×2 品红点（实验室示踪；会被相机重绘覆盖，可能闪烁，**不是给肉眼看的装饰**） |

沿用 navv26 的键照旧：`LUTHOOK` / `LUTSTR`（0..4，0=恒等表，4=卡表原样）/ `REAL`（LUT 卡写 0）
/ `SAFE` / `IDGATE` / `OSDOFF`（AWAY 下被跳过）/ `MUTEKEY` / `UIHOOK` / `SUBMIT_GUARD` 等。

### 2.3 状态机（只有两个状态 + 一个"按住"）

```
            AWAY=1 装机
                 │
                 ▼
        ┌──── pass（取景，我们不占屏）────┐
        │  每帧：读一次键字 → 返回 0      │
        │  （相机帧正常上屏）             │
        └────────────┬───────────────────┘
          点一下 Fn2  │  ▲  点一下 Fn2
     （按下再松开）   │  │
                     ▼  │
        ┌──── menu（我们占屏，navv26 行为）┐
        │  抑制交换 + 冻帧 + 画我们的页     │
        └────────────┬───────────────────┘
                      │ 按住 Fn2 ≥ 2 s（任一状态）
                      ▼
              唯一释放路径 nova_release_run()
         （还原 LUT 两站点 + section + OSD + 键站 + funnel，
           读回校验，日志 restore=ok / FAIL）
```

- **切换是一次状态变更，不是每帧动作**：进菜单做**一次** record 读取 + **一次**整页合成；
  出菜单只改一个状态位（下一帧就真的上屏）。
- **点按在"松开"时判定**：按住的时长 ≥ `EXIT_HARD_MS`(2 s) 就是退出，否则就是切换 ——
  这样"点一下"和"按住"永远不会互相误解。
- **硬件卡的 `KEY_BACK=0x480` 包含 AF/AE 位**：AWAY 在把按键交给菜单之前，会把
  **toggle 位 + 整个 `KEY_BACK` 掩码 + `KEY_AFAE`** 一起清掉。否则"按一下 Fn2"会被
  `nav_key()` 读成 BACK（`0x400 & 0x480 ≠ 0`）→ 直接释放载荷，而不是进菜单。
  所以 AWAY 卡上 navv26 的"单按 BACK = 释放"被替换成"点 = 菜单 / 按住 = 退出"（§2.3）。
  `test_navv28_away.py` A6b 用**硬件掩码**（`KEY_BACK=0x480 KEY_AFAE=0x400`）专门验这一条。
- **其它退出路径照旧走同一份实现**：菜单最后一行 `Exit NOVA`、拔卡（看门狗）、`UNINSTALL=1`。
- **AWAY 下 `FRAMES`/`HOLD` 和 30 秒首帧宽限都无效**：直通卡的意思是"一直直通"；
  300 帧预算会让 LUT 在 5 秒后自己关掉，正好毁掉这张卡。

## 3. 日志怎么读

装好之后 `a:\NOVAHOLD.LOG` 里（只有 AWAY 卡才会打印 `away=` 这一段）：

```
away=1 awaystate=pass awaysw=0 apass=<n> asupp=0 awayent=0 awayex=0 awaybad=0
awaylut=1 awaylutw=0 awaydot=0 awaydots=0 awaykey=0x00000080 osdskip=1
luthook=1 lutst=1 luton=1 lutsel=1 lutcard=1 lutf=<增长> lutr=<增长> apbl=<增长> ...
```

| 字段 | 含义 |
|---|---|
| `awaystate=` | `pass` = 相机在画（模式在工作）；`menu` = 我们占屏；`off` = 装了 AWAY 但钩子没装上 |
| `apass` / `asupp` | 真正放行的交换数 / 菜单抑制的交换数；未释放时 **`frames == apass + asupp`** |
| `awaylut` / `awaylutw` | 装机时那一次 LUT 武装是否执行 / 其 `LUT_OK`(0) 或 `0x6x` 失败码 |
| `awaykey` | 实际latch 的切换掩码（默认 0x80） |
| `osdskip` | `1` = 卡上写了 `OSDOFF` 但 AWAY 故意没装 OSD 平面补丁 |
| `lutf` / `apbl` | **固件每调用一次 LUT apply，就 +1**。这一行在长 = 钩子在"不抢屏"的前提下仍然被固件调用 |

## 4. 构建与验证

```bash
sh port/gx9/navv28/build_navv28.sh
```

它一次做完：编译 → 链接（两次，逐字节一致）→ 密封（GX9S 40 B，可复现）→
静态检查 `check_navv28.py`（188）→ 等价套件 `test_navv28_equiv.py`（181）→
AWAY 套件 `test_navv28_away.py`（131）→ 父套件 `run_parents.sh`（navv19..navv26，2000+）→
`out/away-evidence.txt`（本交付的关键场景存档）→ 发布 `out/GX9LDR_NAVV28.BIN` +
`out/NOVALANG_NAVV28.BIN` → 生成两张桌面卡 → 前后 manifest/BIN/共享文件复核。

单独跑：

```bash
python port/gx9/navv28/check_navv28.py
python port/gx9/navv28/test_navv28_equiv.py --bin port/gx9/navv28/out/navv28.sealed.bin \
                                            --parent out/GX9LDR_NAVV26.BIN
python port/gx9/navv28/test_navv28_away.py --bin port/gx9/navv28/out/navv28.sealed.bin \
                                           --nm port/gx9/navv28/out/navanav.nm.txt
python port/gx9/navv28/check_cfg_navv28.py "C:\Users\Administrator\Desktop\GX9卡-LUT直通\NOVAHOLD.CFG" --profile lut
```

## 5. 上机判据（真机，未跑）

1. 插 `GX9卡-LUT直通` 开机：屏幕上是**相机自己的实时取景**（不是我们的菜单、不是冻住的一帧），
   移动镜头画面会实时变化；**整幅反相**（白纸变黑、黑字变白），颜色大体不变。
2. 换 `GX9卡-LUT直通-无LUT`：画面**正常**，其余一切相同。两张卡必须明显不同。
3. 相机 OSD（对焦框/参数）照常显示（我们不碰 OSD 平面）。
4. 点 Fn2 → 我们的菜单出现；再点 Fn2 → 回取景（画面恢复实时）。
5. 按住 Fn2 2 s → `Restored: OK`，回到标准状态；或直接拔卡（看门狗约 2 s）。
6. 拔卡后把 `a:\NOVAHOLD.LOG` 发回：看 `awaystate=`、`lutf`/`apbl` 是否在长、`osdskip=1`、
   退出后 `restore=ok`。

**三种可能的结果**（详见报告 §4）：
- 反相出现 → LUT 真的作用在实时取景链上，**这就是 S9 那样的实时 LUT**；
- 不反相但 `lutf` 在长 → 钩子在，section 也被写了，但固件没把它用在取景上 → 按
  `reports/lut-capture-2026-12-12.md` 的 H1/H2 继续查（section 重建覆盖 / 两个硬件 bank）；
- `lutf` 一直是 0 → 取景链根本不进 apply（与 `lut-capture` 的 H1 一致），要换站点。

## 6. 文件

| 文件 | 说明 |
|---|---|
| `navanav.c` | **本版唯一改动的源文件**：CFG 三个新键、AWAY 状态机、pass 分支、菜单接管、日志 |
| `navv28_harness.py` | unicorn 机器（= navv26 的机器，仅改名；AWAY 是纯载荷逻辑） |
| `check_navv28.py` | 静态检查 188 条（一个文件改动 / 一条释放路径 / CFG / 启动顺序 / RAM / LUT 模块 / pass 分支结构 / 日志门控） |
| `test_navv28_equiv.py` | `AWAY=0` == navv26 逐字节，14 场景，181 条 |
| `test_navv28_away.py` | AWAY 行为，17 组，131 条 |
| `check_cfg_navv28.py` | 本版自己的卡检查器（**不动共享 `check_card_cfg.py`**），含 `lut` / `lutoff` profile |
| `mk_cards_navv28.py` | 生成两张桌面卡，并在 unicorn 里验证两张卡各自的行为 |
| `run_parents.sh` / `run_inherited.py` | 20 个父套件（navv19..navv26）原文件未改跑在本 BIN 上 |
| `build_navv28.sh` | 一条命令：构建 + 全部验证 + 发布 + 卡 |

## 7. 明确不做 / 未证

- **不改 navv2..navv26**（构建前后 manifest + 31 个 BIN 的 sha256 复核）。
- `AWAY=0` 之外不引入任何新默认值；`AWAY=1` 也不改相机设置（卡上 `REAL=0`）。
- **真机未跑**：取景画面到底反不反相、`lutf` 在真机上是否增长、Fn2 点按手感、
  `AWAYDOT` 是否可见 —— 全部"未证"，见报告 §7。
