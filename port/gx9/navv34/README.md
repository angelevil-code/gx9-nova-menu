# navv34 — navv31 + **直通模式下真的按键采样**（"keys=0" 的根因与修法）

> 2026-12-12 · 交付目录 `port/gx9/navv34/` · 发布物 `out/GX9LDR_NAVV34.BIN`（270 824 B，sha256 `ac918b7d…a6320`）
> 基线：**navv31**（`out/GX9LDR_NAVV31.BIN`，sha256 `eb515cc6…d20e0b`，269 936 B）**整目录复制**；
> 相对 navv31 **只改 `navanav.c` 一个文件**。navv2..navv33 一个字节都没写（构建对受保护树、已发布
> BIN、共享卡检查器做前后 sha256 校验）。
> **真机未跑**：全部结论来自 **navv31 已发布 BIN 的复现（A 级）**、代码（A 级）与 unicorn（A 级，离线）。
> 未证项见 §7 与 `reports/navv34-2026-12-12.md` §6。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 这一版做什么？ | 修 **`AWAY=1` 直通飞行里 `keys=0`**：让按键在直通里被**采样得比一帧快**，并且 **`keys=` 真的会增长**。navv31 的 Fn2 语义（按下沿切菜单 / 再按回取景 / 按住 2 s 释放）**一条不改**。 |
| lead 给的假设成立吗？ | **不成立**，但**症状是真的**。假设"只有抑制路径才轮询键"在 navv31/navv28 上是**错的**：直通分支每帧**都**读一次 `0x062191A8`。在**已发布 navv31 BIN** 上用 unicorn 数内存读：20 次直通交换 = **20 次键字读**，100 次 = **100 次**（`test_navv34_rootcause.py` R2）。 |
| 那 `keys=0` 是什么？ | **两个独立缺陷**：<br>**R1（A 级，计数缺陷）** `keys=` 是 `st.keyev`，navv31 的 **AWAY 路径从头到尾没有给它 +1** —— 直通里点一下 Fn2 只会让 `awaytap` +1，`keys=` 永远是 0。**所以 `keys=0` 不能证明"没收到键"**，它只证明"没人统计这个键"。<br>**R2（A 级，采样缺陷）** 直通里键字只在**交换钩子里每帧读一次**（该卡 ≈43 ms/帧），而直通时**相机固件自己的 UI 任务是活的**（这正是 AWAY 的意义），它读同一个键字并立刻吃掉这个按键。一次 ~100 ms 的点按若在两次交换之间被固件消费掉，我们的**单次采样就什么都看不到** —— 菜单永远不合成。 |
| 凭什么说 R2 而不是"轮询没跑"？ | 现场日志 `suppressed=0` **恰好为 0**：navv31 只要合成一次菜单就会走 `nova_suppress()`，`suppressed` 必然 ≥1。所以**那两次按下的确一次都没变成 tap**（不是"菜单画了被盖掉"）。轮询在跑（R2 的读数），读到的**成分里没有那一位**。菜单模式下同一个键字能出 `keys=66`，是因为菜单模式**相机交换被我们抑制掉**，固件 UI 被饿住，同一个按键在**我们自己的多次采样**里持续存在 —— 这正好解释了两种模式的差别。 |
| 修法？ | ① **5 ms 采样任务**（`KEYPOLL=5`，0 = 关）：只读那一个键字、只记一个"按下沿"闩锁；**零文件 I/O、零像素、零合成、零释放**。② 钩子**仍是唯一的决策点**：每帧仍只读一次键字，把采样任务抓到的沿**合成一次高电平**喂给原有的**按下沿检测器** → 恰好一个 tap；松开仍由下一帧真实采样看到。③ **`keys=` 在 AWAY 路径（直通 + 菜单）也 +1** —— 直通里按 Fn2，`keys` 会增长，这个计数终于能回答它被问的问题。④ 新增 `awaykp=/awaykptask=/awaypoll=/awayhit=/awayedge=/awayfed=/awaykw=`：下一次上机就能**判定**是"键字里没有这一位"（`awayhit=0`，看 `awaykw=` 到底是什么值）还是"采样到了但没动作"。 |
| `AWAY=0` 还是 navv31 吗？ | **是，逐字节**（帧 / 整空间 store 审计 / 日志 / 固件补丁字 / 卡文件 / I/O 计数）。`test_navv34_equiv.py` 对**已发布 navv31 BIN** 跑 14 场景 **182 条**。`KEYPOLL=5` 是默认值但**只在 `AWAY=1` 时**才建任务，AWAY=0 连一个 `acre_tsk` 都不多（`test_navv34_kp.py` K1）。 |
| 断言多少条？ | 本版自有 **802 条**（静态 286 / AWAY=0 等价 182 / AWAY 145 / Fn2 检测器 41 / **采样器 108** / navv31↔navv34 对照 40）＋ 桌面两张卡（各 30 条）＋ 父套件（navv19..navv26 共 20 个套件、**2 677 条**，原文件未改）—— 合计 **3 539 条**。 |
| 上机一句话？ | 插 `GX9卡-navv34-反相`：取景**整幅反相**；**点一下 Fn2 出菜单**（按下就切，直通里也抓得到）；**再点一下回取景**；**按住 2 秒 → `Restored: OK` 并还原**；卡上 `NOVAHOLD.LOG` 的 **`keys=` 会随按键增长**，`awaypoll/awayhit/awayedge/awaykw` 说明我们到底看到了什么。 |

---

## 1. 两张卡（桌面，直接拷到 SD 卡根目录）

| 卡 | CFG | 应该看到什么 |
|---|---|---|
| `GX9卡-navv34-反相` | `AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 REAL=0 AWAYBOTH=1 AWAYLOG=1` + 反相 `NOVALUT.BIN` | 取景**整幅反相**；相机 OSD 照常；**点 Fn2 出菜单 / 再点回取景 / 长按 2 s 释放**；`keys=` 随按键增长 |
| `GX9卡-navv34-反相-无LUT` | 同上，唯一差别 `LUTHOOK=0` | 取景**完全正常**（对照：证明"画面变了"是 LUT 造成的） |

两张卡各 5 个文件：`GX9LDR.BIN`（= `out/GX9LDR_NAVV34.BIN`，270 824 B）、`NOVAHOLD.CFG`、`NOVALUT.BIN`（反相表，2 948 B）、
`NOVALANG.BIN`（navv19 的语言包，75 008 B）、`怎么做.txt`。8.3 安全名、无子目录（PAYLOAD-RULES 6）。
两张卡**只差 `LUTHOOK` 一行**（构建里是硬检查）。

---

## 2. 根因：证据链（这一节是本版的重点）

### 2.1 现场证据（navv31 BIN，卡 `LUT 柯达2383`，2026-12-12 下午）

```
verdict=HOOKED rel=0 suppressed=0 frames=200 passed=200 held_ms=8573
lutf=514 apbl=514 lutcard=1 lutstr=4 lutlive=1
keys=0 keybad=0
```
* 钩子装上、直通生效（`suppressed=0 passed=200`）、LUT 在跑（`lutf/apbl=514`）。
* 用户按了两次 Fn2，两次都只出**相机固件自己的界面**（说明按键到了固件、固件在直通模式下属正常行为），
  我们的菜单一次都没出现。
* `keys=0`。lead 由此判断"载荷一个按键都没收到 ⇒ 直通路径没做按键轮询"。

这张卡上的 BIN 与 `out/GX9LDR_NAVV31.BIN` **逐字节相同**（sha256 `eb515cc6…`，269 936 B）——
所以所有结论都能在离线机器的**同一个镜像**上验证。

### 2.2 假设被否证：直通分支**每帧都读键**

`port/gx9/navv31/navanav.c:2206-2210`：

```c
if (cfg.keyaddr) {
    u32 kw = p_peek32(cfg.keyaddr);     /* <-- 直通分支的每帧一次读 */
    st.keyreads++;
    ...
    act = away_key_act(kw);
```

在**已发布的 navv31 BIN** 上数 `0x062191A8` 的内存读（unicorn `UC_HOOK_MEM_READ`）：

| 直通交换次数 | 键字读次数 |
|---|---|
| 20 | **20** |
| 100 | **100** |

所以"直通不轮询"是**错的**；`keys=0` 与"没读键"无关。（`test_navv34_rootcause.py` R2/R2b 把这条钉住：navv31 与
navv34 都是 100/100。）

### 2.3 真正的两个缺陷

**R1（A 级）`keys=` 在 AWAY 路径上从不 +1。**
`keys=` 打印的是 `st.keyev`（`navanav.c:2861`）。navv31 里能给 `st.keyev` +1 的只有
`nav_key()`（菜单/MENU 态解码，`:1526-1593`）和 2 s 硬退出那一支（`:2445`）——
**直通分支与 AWAY 菜单分支都没有它**。复现（`test_navv34_rootcause.py` R3/R4）：
同一张卡、同样的按下，navv31 **确实会**打开菜单（`awaystate=menu awaytap=1`），但**仍然打印 `keys=0`**。
⇒ `keys=0` 在本版之前**结构上不可能非零**，它无法区分"没收到键"与"收到并按了"。

**R2（A 级）直通里键字每帧只采一次，而直通时相机固件是活的。**
* 该卡 200 次交换 / 8 573 ms ⇒ **≈43 ms 一次交换**，即键字 **≈23 Hz** 采样。
* AWAY=1 时相机固件自己的 UI 任务**正常运行**（这是模式本身），它读**同一个**键字并立刻对按键作出反应
  ——用户看到的"系统固件界面"就是它。
* 一次 ~100 ms 的 Fn2 点按若落在两次交换之间，我们的**单帧采样**就可能完全看不到那一位。
* 反向证据：菜单模式（AWAY=0）下同一个键字能出 `keys=66`。区别不在键字、也不在轮询，而在**相机被我们
  抑制住**：直通里固件 UI 活得越快，键字被消费得越快。
* 决定性的一条：现场 `suppressed=0` **恰好为 0**。navv31 只要成功合成一次菜单就会走
  `nova_suppress()`（`:2228`），`suppressed` 必然 ≥1 ⇒ **那两次按下一次都没变成 tap**，
  不是"画了又被盖掉"。既然轮询在跑（2.2），那就是**采样没吃到**。

复现（`test_navv34_kp.py` K4，A/B 对照，同一张卡、同一个"按键只在两次交换之间存在"的动作）：

```
KEYPOLL=5（navv34） : awaystate=menu awaytap=1 awayfed=1 keys=1 suppressed>=1
KEYPOLL=0（navv31） : awaystate=pass awaytap=0 awayfed=0 keys=0 suppressed=0   <-- 卡上的症状
```

### 2.4 navv34 的修法

| 缺陷 | navv34 的做法 | 代码 |
|---|---|---|
| R2 | **5 ms 采样任务**（`KEYPOLL`，默认 5，0 = 关）：只 `p_peek32(cfg.keyaddr)` 一次、只判按键位、只在 `0→1` 记一个**闩锁**。**没有任何文件 I/O、没有像素、没有合成、没有释放、没有 eglWaitClient**。 | `away_kp_sample()` / `away_kp_task()` / `away_kp_start()` |
| R2 | 钩子**仍是唯一决策点**：每帧仍**只读一次**键字（不变），把采样任务的闩锁**合成一次高电平**（`kd = kw \| away_key`）喂给**原有**的按下沿检测器 → 恰好一个 tap；松开由下一帧真实采样看到（`1→0` 只重新武装）。**什么都不在这里合成。** | 直通分支 / AWAY 菜单分支 |
| R1 | **`keys=` 在 AWAY 路径也 +1**：直通分支与 AWAY 菜单分支各自在 `away_seen` 变化时 `st.keyev++`。直通里按 Fn2，`keys` 就增长。 | 同上两处 |
| 诊断 | `awaykp=`（KEYPOLL）、`awaykptask=`（内核真的建了任务吗）、`awaypoll=`（采样次数）、`awayhit=`（**键字里真的出现了这一位**的次数）、`awayedge=`（按下沿数）、`awayfed=`（钩子用掉的沿数）、`awaykw=0x…`（**读到的非零键字**，最多 4 个） | AWAY 日志行 + 信标 |
| 兜底 | 内核拒绝建任务（`awaykptask=0`）时，**已有的看门狗任务**顺手采一次（250 ms）；日志说明是哪种情形 | `nova_wd_tick()` |

**没有改的**：`away_key_act()` 的按下沿/位判定/2 s 长度语义、`away_try_menu()`、`AWAYBOTH`/`AWAYDB`/`AWAYLOG`、
像素体检只记录不服从、释放路径（仍然只有 `nova_release_run()`/`nova_release_finish()` 一处）、
`AWAY=0` 的整条路径、`nova_suppress()` 的"直通不抑制"拒绝。

**`keys=0` 不是靠"每帧强行进入抑制路径"伪造的**：直通飞行 200 次交换仍然 `suppressed=0 / eglw=0`
（`test_navv34_kp.py` K6、`test_navv34_rootcause.py` R6），只有真正进入菜单的那一次才抑制。

---

## 3. CFG 键（本版新增一个）

| 键 | 默认 | 说明 |
|---|---|---|
| `AWAY` | 0 | 直通模式（navv28 语义不变）。 |
| `AWAYKEY` | 0 | 0 = 由 `KEY_BACK & ~KEY_AFAE` 推导（本卡 = 0x80）；非 0 = 用这个字。 |
| `AWAYDOT` | 0 | 1 = 右上角 2×2 品红标记（实验用）。 |
| `AWAYDB` | 0 | 按下沿去抖（0 = 第一个采样就算）。 |
| `AWAYBOTH` | 1 | 点按进菜单时两块扫描缓冲都画。 |
| `AWAYLOG` | 1 | 直通里每 200 次交换重写摘要 + 状态变化写信标 `a:\NAVAWAY.LOG`。 |
| **`KEYPOLL`** | **5** | **新增**：快采样任务周期（ms）。`0` = 不建任务（退回 navv31 的"每帧一次"）。上限 50。**只在 `AWAY=1` 时生效。** |

`AWAY=0` 时这七个键一个分支都不进（等价套件逐字节证明，且不建任何新任务）。
新键的检查器：`check_cfg_navv34.py`（本目录自己的，不改共享的 `check_card_cfg.py`），
`--profile lut|lutoff|main|off` 会核对 `KEYPOLL=5` 与三档默认值。

---

## 4. 日志与信标：下一次上机要看什么

`a:\NOVAHOLD.LOG`（AWAY 卡片）新增：

```
keys=       直通里按 Fn2 也会增长的按键事件数（本版修的就是这个；以前恒为 0）
awaykp=     KEYPOLL 的实际值（5 = 每 5 ms 采一次；0 = 关）
awaykptask= 1 = 内核真的建了采样任务；0 = 没建成（改由看门狗 250 ms 采）
awaypoll=   采样次数（飞行期间一直在长）
awayhit=    其中"按键位真的置起来"的次数
awayedge=   按下沿个数（按一下 +1；按住不重复）
awayfed=    被交换钩子用掉的按下沿个数
awaykw=     采样任务真正读到的非零键字（最多 4 个，按到达顺序）
```

`a:\NAVAWAY.LOG`（看门狗任务写，截断写，只有最后一行；`AWAYLOG=0` 或 `EXITWATCH=0` 时不写）：

```
NAVV34 away=1 state=menu tap=1 seen=1 ent=1 ex=0 bad=0 fn2ms=0 pix=0x00 db=0 keyreads=4 poll=1 hit=1 apass=3 asupp=1 awaykey=0x00000080
```

**判读表（下一次上机照着看）**：

| 现象 | 结论 |
|---|---|
| `awaypoll=` 一直在长 | 采样任务活着 |
| `awayhit=0`，`awaykw=` 里有非零字 | **键字里没有 0x80 这一位**：按 `awaykw=` 的值改用 `AWAYKEY=`（这才是真正的下一刀） |
| `awayhit>0`，`awayedge>0`，`awaytap=0` | 沿被看到了但检测器没动作（只可能发生在"安装时就按住"，`awayseen` 会说明） |
| `awaytap>0` 但屏幕没变 | 合成被拒：看 `awaypix=` / `awaybad=` |
| `keys=` 随按键增长 | **本版的核心断言在真机上成立** |

---

## 5. 验证（本目录的套件）

| 套件 | 条数 | 断言什么 |
|---|---|---|
| `check_navv34.py` | **286** | 只有一个文件变了（对 navv31）；释放路径唯一；7 个 AWAY 键；按下沿/位判定/只重新武装；像素判据只记录；两缓冲；notice；信标；**采样器：KEYPOLL 的界与默认、1 KiB 栈、AN 优先级、每次采样恰好一次 load、采样器零文件/零像素/零合成/零释放、闩锁只在直通与菜单两处被合并、`keys=` 在这两处 +1、直通仍不抑制** |
| `test_navv34_equiv.py` | **182** | `AWAY=0` 与**已发布 navv31 BIN** 逐字节等价（14 场景：帧/日志/站点字/store 审计/卡文件/I/O 计数/任务数） |
| `test_navv34_away.py` | **145** | 直通不动屏、LUT 装机武装、一次按下进菜单、点按不释放、像素体检不再否决、两缓冲、`AWAYDB`、`AWAYLOG`、信标、长按 `Restored: OK`、菜单里改 LUT 强度立刻生效 |
| `test_navv34_fn2.py` | **41** | 检测器本身：一个采样即事件、长按不重复、两次点按两次切换、松开不是事件、1.9 s 不退 / 2.1 s 退、`AWAYKEY` 替换、AF/AE 单按不切 |
| **`test_navv34_kp.py`** | **108** | **新增**：任务只为 AWAY 建（AWAY=0/KEYPOLL=0/KEYADDR=0 都不建）；一次采样 = 一次 load 且零写键字/零像素/零文件/零 egl/零合成；沿而非电平；**卡上的情形（按键只在两次交换之间）→ navv34 出菜单 + `keys=1`，`KEYPOLL=0` 对照组原样丢失（`keys=0`）**；`keys=` 随按下增长；不伪造抑制；tap/hold 语义不变；内核拒绝时看门狗兜底；键字环形记录 |
| `test_navv34_rootcause.py` | **40** | **navv31 BIN 对照**：同一个"两次交换之间的按键"，navv31 丢失（`pass/keys=0`）而 navv34 抓到；**两者的键字读次数都是 100/100**（否证"直通不轮询"）；navv31 有菜单时仍 `keys=0`（否证"keys 能当轮询计数"）；两者都不伪造抑制 |
| `mk_cards_navv34.py` | 60（每卡 30） | 两张卡在 unicorn 里各跑一遍（装机/直通/LUT 是否武装/**两次交换之间的按键也能出菜单且 keys=1**/长按退出/还原） |
| `run_parents.sh` | **2 677** | navv19..navv26 的 20 个父套件原文件未改 |

**刻意不跑的**：navv28/navv31 的 `test_navv28_away.py` / `test_navv31_rootcause.py`（断的是各自父本的语义），
以及 `test_navv28_equiv.py`（被本目录的等价套件取代，父本换成 navv31）。理由写在 `run_parents.sh` 头部，不是漏跑。

---

## 6. 上机三步判据（`reports/navv34-2026-12-12.md` §5 是给用户的一页版）

1. **反相**：`GX9卡-navv34-反相` 取景整幅负片；`…-无LUT` 完全正常。两张必须明显不同。
2. **Fn2 出菜单**：**点一下**（按下就切）→ 我们的菜单；**再点一下** → 回取景。
   卡上：`awaytap` +1、`awayfed` ≥1、`awaypoll` 一直在长、**`keys` +1**、状态 `pass→menu→pass`。
3. **长按释放**：按住 2 秒 → 先菜单、然后 `Restored: OK` 停约 2 秒 → 相机标准状态。
   卡上：`exit=hard released=1 restore=ok`，`a:\NAVAWAY.LOG` 最后一行 `fn2ms>=2000`。

**如果第 2 步还是不出菜单**：看 `awayhit=`/`awaykw=`（§4 判读表）——
`awayhit=0` 说明键字里没有 0x80，这不是采样问题，是 `AWAYKEY` 选错了字，`awaykw=` 会直接给出正确的值。

---

## 7. 未证清单（真机才能回答）

| # | 未证 | 怎么证 |
|---|---|---|
| 1 | 真机上相机固件是否真的在**一帧之内**吃掉 Fn2 的键字（R2 的物理机制） | 上机点一下 Fn2，看 `awayhit=`：`>0` 说明 5 ms 采样吃到了；`=0` 说明键字里根本没这一位（看 `awaykw=`） |
| 2 | 直通里 `acre_tsk()` 是否建得起来（内核任务表、优先级 210、1 KiB 栈） | `awaykptask=`：1 = 建成；0 = 没建成（看门狗 250 ms 兜底，仍比 navv31 多一个采样点） |
| 3 | 5 ms 周期在真机 tick 上的实际粒度（ITRON `dly_tsk` 可能按 10 ms 取整） | `awaypoll=` 除以飞行秒数：≈100–200/s 为 5–10 ms |
| 4 | 采样任务对画面/实时性的影响 | 反相卡直通取景是否流畅；`apass=` 与 navv31 同秒数下比较 |
| 5 | 菜单期间 LUT 是否仍作用在取景上 | 菜单里改强度 → 回直通看画面变化 |
| 6 | `keys=` 在真机上是否真的随按键增长（本版核心断言） | 上机按 3 次 Fn2，`keys` 应 ≥3 |

---

## 8. 复现命令

```bash
cd port/gx9/navv34
sh build_navv34.sh                    # 全链：构建 + 静态 + 等价 + AWAY + Fn2 + 采样器 + 根因对照 + 父套件 + 两张卡
python -B test_navv34_kp.py --bin out/navv34.sealed.bin --nm out/navanav.nm.txt
python -B test_navv34_rootcause.py \
    --bin31 ../../out/GX9LDR_NAVV31.BIN --nm31 ../navv31/out/navanav.nm.txt \
    --bin34 out/navv34.sealed.bin --nm34 out/navanav.nm.txt
python -B test_navv34_equiv.py --bin out/navv34.sealed.bin \
    --parent ../../out/GX9LDR_NAVV31.BIN --parent-nm ../navv31/out/navanav.nm.txt
python -B mk_cards_navv34.py --force  # 重建桌面的两张卡
```
