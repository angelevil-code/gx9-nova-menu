# navv31 — navv28 的 LUT 直通 + **修好「按 Fn2 调不出菜单」**，并做成能日常用的形态

> 2026-12-12 · 交付目录 `port/gx9/navv31/` · 发布物 `out/GX9LDR_NAVV31.BIN`
> 基线：**navv28**（`out/GX9LDR_NAVV28.BIN`，sha256 `3d3e56aa…3f67`）**整目录复制**而来；只改
> `navanav.c` 一个文件。navv2..navv28 一个字节都没改（构建对整棵受保护树、32 个已发布 BIN、
> `check_card_cfg.py`、`verify_all.sh` 做前后 sha256 校验）。
> **真机未跑**：全部结论来自 `navv28 BIN` 的复现（A 级）、代码（A 级）与 unicorn（A 级，仅离线）。
> 未证项见 `reports/navv31-2026-12-12.md` §6。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 这一版做什么？ | navv28 的直通（取景 + 照片都反相、LUT 在实时取景里看得见）**原样保留**，把「按 Fn2 出不来菜单」修掉，并让直通模式**自己会说话**（日志 + 信标文件）。 |
| Fn2 为什么失效？ | 两个独立缺陷，都在 navv28 的 BIN 上复现了：① 点按触发的**菜单合成**被**安装期像素体检**一票否决（`front_looks_like_pixels()` 返回非 0 就 `return 0`），直通时被扫的那块是**相机实时帧**，体检本来就不是给它用的；② 动作绑在**松开**那一个采样上，按一下要**两个采样**（一个高、一个低）才算数，松开被漏掉就什么都不发生；③ 直通分支在 `log_periodic()` 之前就 return，**失败一行日志都不留** —— 所以现场看起来就是「按了没反应，卡上还是 when=install」。 |
| 修法？ | 判定改成 **按下沿 + 位判定**（`kw & away_key`，绝不做整字比较），松开只负责「重新武装」；按住 ≥2 s 仍然走唯一释放路径。像素体检从「服从」改成「**只记录**」（`awaypix=`）。菜单默认**两块扫描缓冲都画**（`AWAYBOTH=1`）。直通里定期重写摘要（`AWAYLOG=1`），每次状态变化让看门狗写一行 `a:\NAVAWAY.LOG`。长按退出带 navv22 的 **`Restored: OK`** 提示。 |
| `AWAY=0` 还是 navv28 吗？ | **是**，逐字节（帧 / 日志 / 站点字 / store 审计 / 卡文件 / I/O 计数），`test_navv31_equiv.py` 14 个场景 **182 条**，父本 = 已发布的 navv28 BIN。 |
| 断言多少条？ | 本版新写 **219（静态）+ 182（等价）+ 142（AWAY）+ 41（Fn2 检测器）+ 27（根因对照）= 611 条**；两张卡在 unicorn 里各 **21 条**；另有 navv19..navv26 父套件原文件未改跑在本 BIN 上（`run_parents.sh`，2000+ 条）。 |
| 上机一句话？ | 插 `GX9卡-LUT直通2`：**取景反相**；**点一下 Fn2（按下就切）出菜单**；**再点一下回取景**；**按住 2 秒 → `Restored: OK` 并还原**。插 `GX9卡-LUT直通2-无LUT`：取景正常。 |

---

## 1. 两张卡（桌面，直接拷到 SD 卡根目录）

| 卡 | CFG | 应该看到什么 |
|---|---|---|
| `GX9卡-LUT直通2` | `AWAY=1 LUTHOOK=1 LUTSTR=4 REAL=0 AWAYBOTH=1 AWAYLOG=1` + 反相 `NOVALUT.BIN` | 取景**整幅反相**；相机 OSD 照常；**点 Fn2 出菜单 / 再点回取景 / 长按 2 s 释放** |
| `GX9卡-LUT直通2-无LUT` | 同上，唯一差别 `LUTHOOK=0` | 取景**完全正常**（对照：证明「画面变了」是 LUT 造成的） |

两张卡各 5 个文件：`GX9LDR.BIN`（= `out/GX9LDR_NAVV31.BIN`，269 936 B）、`NOVAHOLD.CFG`（486 B）、
`NOVALUT.BIN`（反相表，2 948 B）、`NOVALANG.BIN`（navv19 的语言包，75 008 B）、`怎么做.txt`。
8.3 安全名、无子目录（PAYLOAD-RULES 6）。

---

## 2. Fn2：navv28 为什么是死的，navv31 怎么修

### 2.1 线索复盘：`away_try_menu()` / `st.away_want` / `st.away_key` 的真逻辑

navv28 的直通状态机（`navanav.c:1869-1898`、`2053-2120`）：

```
按下(位=1)  → 只记时： away_hold=1, away_held=now, keyev++      —— 不动作
松开(位=0)  → 才动作： 时长<2 s ⇒ 切菜单； ≥2 s ⇒ EXIT_HARD
切菜单       → away_want=1 ⇒ 下一次交换 away_try_menu()
```

两件事同时成立才出菜单：**(a) 某次交换看到位=1**，**(b) 之后某次交换看到位=0**。
`st.away_key` 本身没问题：`away_toggle_mask()` = `KEY_BACK & ~KEY_AFAE` = `0x480 & ~0x400` = **0x80**，
真机日志 `awaykey=0x00000080` 也印证了这一点；`away_want` 的置位路径本身也是通的。

**lead 指出的「进菜单前清掉 `away_key|key_back|key_afae`」不是根因**：那一行
（`navanav.c:2248`）在**MENU 分支**里，读的是「进菜单之后」的按键解码；直通/切菜单这条路径从头到尾
不用它。它只解决 v1 的「第一下就释放」——因为菜单里还按着的 Fn2 会被 `nav_key()` 当成 BACK。

### 2.2 真正的两个缺陷（都在 navv28 的 BIN 上复现）

**D1（A 级）点按触发的合成被「安装期像素体检」否决。**

```c
static u32 away_try_menu(void) {
    why = rec_load(RO_SCR_LCD, &r);
    if (why) return 0u;
    if (front_looks_like_pixels(r.front, r.stride)) return 0u;   /* ← 一票否决 */
    ...
}
```

`front_looks_like_pixels()` 是 `pix_guard()` 的**首帧**判据：它只接受「alpha 字节在 90% 采样上等于
0x00 或 0xFF」的缓冲，否则返回 `0x16`。安装期（navv26/navv28 的 `pix_guard`）看到的是相机画出来的
**UI/OSD 页**；直通状态点按的那一刻，被扫的缓冲是**相机实时帧**——完全另一类内容。
一旦判据不认它，`away_try_menu()` 返回 0，`away_want` 每帧重试、3 秒后放弃，只把 `awaybad` +1：
**屏幕上什么都没有，日志里也什么都看不出来**。

复现（`test_navv31_rootcause.py` R1，用**已发布的 navv28 BIN**）：

```
navv28  像素判据=0x16  点按后 awaystate=pass  awaybad=1  composed=0   ← 现场症状
navv31  像素判据=0x16  点按后 awaystate=menu  awaypix=0x16 awaybad=0    ← 只记录、不服从
```

**D2（A 级）动作绑在「松开」采样上，一次点按要两个采样。**

`away_key_act()` 只在 `位=0` 且 `away_hold=1` 时返回动作。于是：
* 松开那一次交换被漏掉（另一个 surface/另一核的交换吃掉、或键字里 AF/AE 位拖尾）⇒ **整次点按消失**。
  复现：R2 —— 只给按下采样，navv28 仍是 `pass`（`awaysw=0`），navv31 已经 `menu`（`awaytap=1`）。
* 按下被看到、松开被漏掉 ⇒ `away_hold` 一直锁着，**下一次按下会被当成「按满 2 s」直接释放载荷**
  —— 这正是 navv28 第一版的 bug 方向（v1：第一下就释放）。

**D3（A 级）直通里的失败不可见。** 直通分支在 `log_periodic()` 之前 `return 0u`，所以直通飞行
**永远不重写日志**：一次被吞掉的点按和「钩子根本没跑」在卡上完全一样（都是 `when=install`、
`apass=0`）。这就是那张卡为什么只留下一行安装日志。

复现：R4 —— 300 次直通交换后，navv28 仍是 `when=install apass=0`；navv31 是 `when=final apass=200`、
`keyreads=200`。

### 2.3 navv31 的修法（逐条对应上面的 D）

| 缺陷 | navv31 的做法 | 代码 |
|---|---|---|
| D2 | **动作在按下沿**：`0→1`（去抖后）就切菜单，`1→0` 只做「重新武装」，永远不需要松开采样 | `away_key_act()` |
| D2 | 位判定：`on = (kw & st.away_key) != 0`，不做 `kw ==` / `kw !=` 的整字比较；按住 2 s 用**电平**判（`away_hold && now-press_t >= EXIT_HARD_MS`），漏采样也不会丢 | 同上 |
| D2 | 去抖可选：`AWAYDB=0`（默认，第一个采样就算）..`8`；默认 0 是刻意的——**一次按下绝不需要第二次确认** | `AWAYDB` |
| D1 | 像素判据**只记录不服从**：`st.away_pix = front_looks_like_pixels(...)`，然后照画；`rec_load()` 已经校验过指针/几何，写是安全的。判据值进日志 `awaypix=` | `away_try_menu()` |
| D1 | 菜单默认**两块扫描缓冲都画**（哪块被扫读不出来）：`AWAYBOTH=1`；`0` = navv28 的前缓冲单画 | `AWAYBOTH` |
| D3 | 直通里每 `LOG_PERIOD_FRAMES`（200）次交换重写一次摘要：`AWAYLOG=1` | 直通分支 |
| D3 | 每次状态变化（点按/进菜单/退出/长按/合成被拒）置 `away_bcn`，由**看门狗任务**写一行 `a:\NAVAWAY.LOG`（截断写，只有最后一行）。显示回调里不碰文件 I/O | `away_beacon_write()` |
| 附带 | 长按退出现在**真的显示 `Restored: OK`**：直通里先取一次屏（一次合成）再走 navv22 的 notice + 2 s 保持；取不到屏才退回 navv28 的「无提示立即释放」 | `away_take_for_exit()` |
| 附带 | Looks 页第 0/1 行（LUT On/Off、select）改为**跟随 section 真实状态**。以前页面显示 OFF/Identity 而 section 是 flags=0x07/mode=7，于是**菜单里改一次强度就会把 LUT 关掉**（confirm 送的是 (0,0)） | `v21_looks_sync()` |

**没有改的**：`away_toggle_mask()`（0x80 的推导）、MENU 分支里那行掩码、navv26 的菜单键解码、
两个 LUT 模块与中继、`AWAY=0` 的整条路径、释放路径（`nova_release_run()` 仍然只有一个实现）。

---

## 3. CFG 键（navv31 新增三个，默认值就是「日常用」的那一档）

| 键 | 默认 | 说明 |
|---|---|---|
| `AWAY` | 0 | 直通模式（navv28 的语义不变）。0 = navv28 的飞行。 |
| `AWAYKEY` | 0 | 0 = 从 `KEY_BACK & ~KEY_AFAE` 推导（本卡 = 0x80）；非 0 = 用这个字。 |
| `AWAYDOT` | 0 | 1 = 右上角 2×2 品红标记（实验用）。 |
| **`AWAYDB`** | **0** | 按下沿的去抖：需要连续 `N+1` 个采样一致才认。0 = 第一个采样就算（推荐）。 |
| **`AWAYBOTH`** | **1** | 点按进菜单时两块扫描缓冲都画。哪块被扫读不出来，多画一块只在点按时付一次代价。 |
| **`AWAYLOG`** | **1** | 直通里每 200 次交换重写摘要 + 状态变化写信标 `a:\NAVAWAY.LOG`。 |

三个键都只在 `AWAY=1` 时有效；`AWAY=0` 的飞行一个分支都不进（等价套件逐字节证明）。
**新键的检查器**：`check_cfg_navv31.py`（本目录自己的，不改共享的 `check_card_cfg.py`），
`--profile lut|lutoff|main|off` 会核对这三档默认值。

---

## 4. 日志与信标：下一次上机要看什么

`a:\NOVAHOLD.LOG`（安装行 + 直通里每 200 帧重写的摘要行）新增：

```
awaytap=   真正变成「切菜单」的次数          awayseen= 按下沿被看见的次数
awayfn2=   上一次按住的毫秒数（<2000 点按，>=2000 长按退出）
awaypix=0x 切换那一帧，安装期像素体检的判决（0x00 = 会通过；非 0 = navv28 会因此吞掉这次点按）
awaydb= awayboth= awaylog=  三个新键的实际值
```

`a:\NAVAWAY.LOG`（看门狗任务写，截断写，只有最后一行；`AWAYLOG=0` 或 `EXITWATCH=0` 时不写）：

```
NAVV31 away=1 state=menu tap=1 seen=1 ent=1 ex=0 bad=0 fn2ms=0 pix=0x00 db=0 keyreads=1 apass=0 asupp=1 awaykey=0x00000080
```

**判读**：`seen` 涨而 `tap` 不涨 ⇒ 检测器看到按下但没被允许动作（只可能发生在「安装时就按住」那种）；
`tap` 涨而 `state` 不变、`bad` 涨 ⇒ 合成没成功（`pix=` 会给原因）；`fn2ms>=2000` ⇒ 那次是长按退出。

---

## 5. 验证（本目录的套件）

| 套件 | 条数 | 断言什么 |
|---|---|---|
| `check_navv31.py` | 219 | 只有一个文件变了；释放路径唯一；6 个 AWAY 键；按下沿/位判定/只重新武装；像素判据只记录；两缓冲；notice；信标；直通仍放行；日志块在 `if (cfg.away)` 里 |
| `test_navv31_equiv.py` | 182 | `AWAY=0` 与**已发布 navv28 BIN** 逐字节等价（14 场景：帧/日志/站点字/store 审计/卡文件/I/O 计数） |
| `test_navv31_away.py` | 142 | 直通不动屏、LUT 装机武装、**一次按下就进菜单**、点按不释放、像素体检不再否决、两缓冲、`AWAYDB`、`AWAYLOG`、信标、长按 `Restored: OK`、菜单里改 LUT 强度立刻生效并保留到直通 |
| `test_navv31_fn2.py` | 41 | 检测器本身：一个采样即事件、长按不重复、两次点按两次切换、松开不是事件、1.9 s 不退 / 2.1 s 退、`AWAYKEY` 替换、AF/AE 单按不切、安装时按住不算 |
| `test_navv31_rootcause.py` | 27 | **navv28 BIN 对照**：同样的卡、同样的动作，navv28 吞掉这次点按（pass + awaybad），navv31 出菜单 |
| `mk_cards_navv31.py` | 2×21 | 两张卡在 unicorn 里各跑一遍（装机/直通/LUT 是否武装/一次按下进菜单/长按退出/还原） |
| `run_parents.sh` | 2000+ | navv19..navv26 的 15 个父套件原文件未改 |

**刻意不跑的**：navv28 的 `test_navv28_away.py`（A6/A6b/A7/A14 断的是 navv28 的语义：松开才动作、
长按无提示），以及 navv28 的 `test_navv28_equiv.py`（被本目录的等价套件取代，父本换成 navv28）。
理由写在 `run_parents.sh` 头部，不是漏跑。

---

## 6. 上机三步判据（`reports/navv31-2026-12-12.md` §5 是给用户的一页版）

1. **反相**：`GX9卡-LUT直通2` 取景整幅负片；`…-无LUT` 完全正常。两张必须明显不同。
2. **Fn2 出菜单**：**点一下**（按下就切，不用按住）→ 我们的菜单；**再点一下** → 回取景。
   卡上：`awaytap` +1、`awayent=1`、状态 `pass→menu→pass`。
3. **长按释放**：按住 2 秒 → 屏幕先是菜单、然后 `Restored: OK` 停约 2 秒 → 相机标准状态。
   卡上：`exit=hard released=1 restore=ok`，`a:\NAVAWAY.LOG` 最后一行 `fn2ms>=2000`。

---

## 7. 未证清单（真机才能回答）

| # | 未证 | 怎么证 |
|---|---|---|
| 1 | 真机直通时那块被扫的缓冲到底会不会触发像素体检（会 = D1 就是现场根因；不会 = D2/D3 解释） | 上机点一下 Fn2 后看日志 `awaypix=`：非 0x00 就是它 |
| 2 | 直通状态下 hook 的交换率（一次 100 ms 的点按能不能至少被采到一次） | `keyreads=` 除以飞行秒数；`awayseen=` 是否随每次按下 +1 |
| 3 | 菜单到底画在哪块缓冲上（AWAYBOTH=1 已经两块都画，覆盖两种可能） | 出菜单即为证；若仍不出，把 `AWAYBOTH=0` 再试（对照） |
| 4 | 菜单期间 LUT 是否仍作用在取景上（离线只能证「section 还是我们的、relay 还在写」） | 菜单里改强度 → 回直通看画面变化 |
| 5 | 看门狗写信标对相机的影响（与写 `NOVAHOLD.LOG` 是同一条 `p_file_write` 路径） | 上机后看 `a:\NAVAWAY.LOG` 是否存在且是最后一行 |
| 6 | `AWAYDB=0` 在真机上会不会被键字抖动误触发 | 若 `awaytap` 比实际按的次数多，改 `AWAYDB=1` |

---

## 8. 复现命令

```bash
cd port/gx9/navv31
sh build_navv31.sh                                   # 全链：构建 + 静态 + 等价 + AWAY + Fn2 + 根因 + 父套件 + 两张卡
python -B test_navv31_rootcause.py \
    --bin28 ../../out/GX9LDR_NAVV28.BIN --nm28 ../navv28/out/navanav.nm.txt \
    --bin31 out/navv31.sealed.bin --nm31 out/navanav.nm.txt     # 根因对照（navv28 vs navv31）
python -B test_navv31_away.py --bin out/navv31.sealed.bin --nm out/navanav.nm.txt
python -B test_navv31_fn2.py  --bin out/navv31.sealed.bin --nm out/navanav.nm.txt
python -B mk_cards_navv31.py --force                 # 重建桌面的两张卡
```
