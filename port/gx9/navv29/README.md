# navv29 — 只读的「LUT 消费链」仪表（CFG `LUTINSTR`）

> 2026-12-12 · 交付目录 `port/gx9/navv29/` · 发布物 `out/GX9LDR_NAVV29.BIN`
> 基线：**navv26**（`out/GX9LDR_NAVV26.BIN`，sha256 `3c1df6ae…537f2`）**整目录复制**而来；
> navv26 及更早目录**一个字节都没有改**（构建对 `port/gx9/navv2..navv26`、`novahold`、`novanav`、
> `hookdraw`、`repo/` 做前后 manifest 校验，对 30 个已发布 BIN 做前后 sha256 校验）。
> **真机未跑**：全部结论来自真固件字节 + unicorn + 真机日志（navv26 totalcard）；未证项见 §10。

---

## 0. 一页纸（先看这段）

| 问题 | 答案 |
|---|---|
| 这张卡是干什么的？ | 回答一个只有真机能答的问题：**拍照时，LUT section 有没有被推给硬件？** 它是一台**只读**仪表：三个 4 字节探针只计数、只记录，不改相机状态。 |
| 装在哪？ | `apply 0x0403E990`（计数 `ap_calls`）· `0x04046828` staging 上传（`up_calls`）· `0x040466C4` bank 控制字（`bnk_calls`，记最后一次 `r0/r1`）。三个都**按 unit 分开计数**（取景 unit=0 / 拍照 unit=1）。 |
| 怎么取数据？ | 菜单第 1 页最后一行 **`Snapshot`**，SET 一次写一个块进 `a:\NAVINSTR.LOG`：三个镜像池 17 个槽的 section 头+签名、staging 64 B、全部计数器。第一次按=`ph=before`，第二次=`ph=after`，之后交替。 |
| 判据？ | **`ap_u1/up_u1/bnk_u1` 不动、`aplr` 没有新值** ⇒ 拍照链完全没推硬件（H4 成立，照片带 look 要换路线）。**任一 unit=1 计数涨了** ⇒ 有一条静态没找到的运行时路径（H2），顺着 `bnk` 的 `r0/r1` 和 `aplr` 的新 LR 找注入点。**unit=1 不动但出现新 LR** ⇒ 有新调用者但推的是 unit=0。 |
| 为什么不能只看总数？ | 持屏期间显示链一直在跑（真机日志 `frames=410/27.4 s`），`ap_calls/up_calls/bnk_calls` 本来就会涨。**unit=1 的三元组**和**LR 集合**才是判据。 |
| `LUTINSTR=0` 和 navv26 一样吗？ | **逐字节等价**（帧 / 日志 / 站点字 / store audit / 卡文件），`test_navv29_equiv.py` 81 条；唯一的差别是“上一次仪表飞行留下的探针字会被还原”（3 条代码写 + 一行 `instrleft=7`），见 §9。 |
| 验证多少条？ | 本版新写 **383** 条（check 129 / equiv 81 / instr 173）+ navv26 及更早父套件 **1923** 条原文件跑在本 BIN 上，全过。 |
| 上机一句话？ | 插卡 → 第 1 页最后一行 `Snapshot` 按 SET（before）→ **直接按快门拍一张**（不要退菜单）→ 再按 SET（after）→ `a:\NAVINSTR.LOG` 取回对比。 |

---

## 1. 为什么要有这台仪表

`reports/gx9-mirror-builder-2026-12-12.md`（A 级）证明 GX9 是**生产者/消费者分离**：

```
生产者  0x041C7E80  每张照片都重建 section（unit=1、flags/mode 按样式表写）
消费者  0x0403E990 apply → 0x0403E87E committer → 0x040466C4 bank / 0x04046828 staging
```

静态 BL 闭包 84+136+5 个函数里：**0 个 bank 写点、0 个 `blx reg`、0 条尾跳进 apply/committer**。
所以照片不带 look 只剩两种解释：

* **H4**：编码器根本不读这张 bank（照片链完全没推硬件）；
* **H2**：有一条运行时路径（消息队列/另一个任务）把 stills section 交给 apply/committer 了。

静态到这就到头了。**这台仪表就是把 H2/H4 分开的最小装置**：在三个消费者入口上只读计数，
按 unit 归因，并在按快门前后各取一次快照。

---

## 2. 三个探针（全部 A 级地址）

| # | 地址 | 原 4 字节 | 被搬进 relay 的指令 | 跳板 | 记录 |
|---|---|---|---|---|---|
| 0 | `0x0403E990` apply | `10 b5 88 b0` | `push {r4,lr}` ; `sub sp,#0x20` | `0x03E9F0C8` | `ap_calls`、`ap_u0/ap_u1`（`[sec+0]`）、`aplra/b/o`（LR 分类）、8 槽 distinct-LR ring、最后一次 `lr/sec/unit/flags/value/mode/sig0/sig1` |
| 1 | `0x04046828` staging | `2d e9 f0 43` | `push.w {r4-r8,sb,lr}` | `0x03E9F0D0` | `up_calls`、`up_u0/up_u1`（`[desc+0]`）、最后一次 `r0/unit` |
| 2 | `0x040466C4` bank | `81 88 02 68` | `ldrh r1,[r0,#4]` ; `ldr r2,[r0]` | `0x03E9F0D8` | `bnk_calls`、`bnk_u0/bnk_u1`、最后一次 `r0/r1/unit/value` |

**为什么是 B.W 不是 BL**：BL 会把 LR 改成 `site+4`，而入口钩必须保留调用者的返回地址——
被搬走的 `push {…,lr}` 要压的正是它。B.W 不写 LR，所以 relay 里不需要保存/恢复返回地址。
**跳板** = `ldr.w pc,[pc,#0]` + `.word <relay|1>`，8 字节，三个放在 `0x03E9F0C8/+0D0/+0D8`
（= `STUB_SLOT+48..+71`，就是 navv4 的 OSDOFF 槽）。

> **硬约束**：`LUTINSTR=1` 要求 **`OSDOFF=0`**（28 字节槽是仪表的）。同时写 `OSDOFF=1` 时
> 仪表 fail-closed：`instrst=0x85`、一个字都不写、飞行照常（swap 钩不受影响）。
> 上一次 OSDOFF 飞行留下的 28 字节 stub 会让仪表拒绝（`0x82`）；拔电池一次即清。

---

## 3. 「只读」是怎么证明的（三层，全部可复算）

### 3.1 静态（`check_navv29.py` R 组，129 条里的 60 条）

从**链接后的反汇编**逐条重算三个 relay：

* **0 条** `bl/blx/bx/svc/smc/mcr/mrc/msr/ldrex/strex/cps` —— 不调用、不碰 CP15/cache；
* **每一条 `str/strh/strb` 的目标**都必须是本模块自己的 BSS 字（基址寄存器由 `ldr rX,=symbol`
  的字面量加载，字面量解析出的地址落在 `g_instr_*` 块内，块在 payload 窗口 `0x00AA6024..0xAA60B8`）；
  唯一的例外是 apply/upload 的 `push {r2,r3}`/`pop {r2,r3}` **配对寄存器保存**，而它写的 8 字节
  正好被随后的 `push {r4,lr}`（apply）或 `push.w {r4-r8,sb,lr}`（upload）**原样覆盖**，所以到
  续点时栈与原生入口逐字节相同；bank 探针**完全不用栈**；
* **搬走的指令**与固件字节逐字节相同（构建期也从 `.o` 里验过一遍）；
* **跳回字面量** = 分析过的续点地址 `|1`（`0x0403E995 / 0x0404682D / 0x040466C9`）；
* **站点字/邻居字**与 `out/gx9_dec/03_program.bin` 一致（现场重算，不看 C 头文件）；
* `nav_instr.c` 里出现的 `0x03E8xxxx..0x04xxxxxx` 常量必须全部在已分析的 A 级集合里
  （防止“再猜一个地址”）。

### 3.2 运行期（`test_navv29_instr.py` I2/I3/I4，每个站点 × 两个 unit）

用**真固件函数**跑两遍——一遍不打补丁（reference），一遍打补丁——把 15 个通用寄存器
全部先写成不同的已知值，跑到续点地址停住，比较：

| 站点 | 结果 |
|---|---|
| apply `0x0403E994` | 15 寄存器 + SP + LR **全等**；栈窗口 512 B + section `0xC20` **逐字节相同** |
| upload `0x0404682C` | 15 寄存器 + SP + LR **全等**；栈窗口逐字节相同 |
| bank `0x040466C8` | 15 寄存器 + SP + LR **全等**；**零栈写**；descriptor 不变 |

再挂一个内存写钩子，逐条记录钩内所有写：**只允许**本模块 BSS + 被搬走的 `push` 自己会写的
那段栈字节，别的地址一个都没有。**CPSR** 的 NZCV 是 AAPCS 的 caller-saved，钩内会被改写；
静态检查证明三个被钩函数在**第一条读标志指令之前**都已经自己写标志（`lsrs/movs/subs`），
所以对固件行为零影响（这就是 R 组最后 6 条）。

### 3.3 整程（`test_navv29_equiv.py` + `test_navv29_instr.py` I6b）

* `LUTINSTR=0`：整程 store audit 与 navv26 **完全相同**（0 条新增写）；三个站点字、stub 槽、
  卡文件、帧、日志全同。
* `LUTINSTR=1`：唯一的固件写是**三个 4 字节分支字**（+ 三个 8 字节跳板）；退出走**唯一释放路径**
  把三处原样写回并回读（`site=0x0403E990:B088B510/B088B510` 等三行）。

---

## 4. 日志 `a:\NAVINSTR.LOG` 怎么读

每次按 `Snapshot` 追加一个块，**每行以 `ph=before` / `ph=after` 开头**：

```
ph=boot v=1 t=0 inst=0x00000000 left=0 cap=12288                  ← 装钩成功时一行
ph=before v=1 sn=0 t=4242 inst=0x00000000 left=0 ap=11 up=22 bnk=33 apu0=9 apu1=2 upu0=1 upu1=1 bnku0=3 bnku1=4 aplra=5 aplrb=6 aplro=7 aplrn=3
ph=before aplr n=3 lr0=0x0403F322 lr1=0x0403E07A lr2=0x0403DEAD
ph=before ap lr=0x0403DEAD sec=0x073A0000 unit=1 flags=7 value=9 mode=7 sig=0x11111111,0x22222222 ptr=1
ph=before up r0=0x073A1000 unit=1
ph=before bnk r0=0x073A1000 r1=0x12345678 unit=1 value=0xBEEF
ph=before img pool=0 idx=0 sec=0x0738E50C valid=1 unit=0 flags=0 value=256 mode=1792 sig=0xA0000000,0x4C330000
…（pool=0 共 8 行、pool=1 共 8 行、pool=8 1 行）
ph=before stage +00 5A5A0000 5A5A0001 5A5A0002 5A5A0003
…（+10/+20/+30 共 4 行，64 字节）
```

| 字段 | 含义 |
|---|---|
| `sn` / `t` | 第几次快照 / `p_ticks()`（ms） |
| `ap/up/bnk` | 三个入口的总调用数（**会被显示链推高，不是判据**） |
| `apu0/apu1` 等 | 按 unit 分开的调用数。**unit=1 = stills section**（`0x041C7E80` 把 record kind 归一成 0/1） |
| `aplra/aplrb/aplro` | apply 的 LR 分类：`0x0403F322`（dispatcher/取景）、`0x0403E07A`（fixed-image path）、其它 |
| `aplr n=… lr0=…` | 出现过的**不同** LR（最多 8 个，按首次出现顺序）——新 LR 就是“新调用者” |
| `ap lr=… sec=…` | 最后一次 apply：返回地址、section 指针、`unit/flags/value/mode/签名` |
| `up r0=… unit=` | 最后一次 staging 上传的描述符与 unit |
| `bnk r0=… r1=… unit=… value=` | 最后一次 bank 控制字：`unit=0` → `0x7C028000/4`，`unit≠0` → `0x7C028E00/2`；`value` 是写进寄存器的值 |
| `img …` | 三个镜像池的 section 头（`sec[0]/sec+4/sec+6/sec+8`）与 8 字节签名；`valid=0` 表示指针不合法（不会去解引用） |
| `stage +nn` | `0x05EEE9FC` 起 64 字节 staging（729 节点上传的落点） |
| `inst=` | 装钩判决：`0x00` 成功；`0x81` 站点字不符；`0x82` 槽位不是我们的；`0x85` OSDOFF 占槽；`0x83` 编码失败；`0x84` 回读失败 |
| `instrleft=` | （只在上一次仪表飞行留下探针字、本次被还原时出现）位掩码 1/2/4 |
| `trunc=1` | 日志满 12 KiB，旧内容整块丢弃重开（不会留半块） |

---

## 5. 判据：三种结果各意味着什么

把 `ph=after` 块与 `ph=before` 块逐项对比，**只看这两个**：

1. `apu1 / upu1 / bnku1` 有没有增加；
2. `aplr` 的集合有没有变大（出现拍前没有的返回地址）。

| 结果 | 含义 | 下一步 |
|---|---|---|
| **A** 三个 unit=1 计数都不动、`aplr` 无新值 | 拍照链**完全没有**把 section 推给硬件。**H4 成立**：编码器不读这张 bank。 | “照片带 look”换路线：PS `0x0c` 指针 / 编码前再注入；继续在 bank 上做文章是白费。 |
| **B** 任一 unit=1 计数增加（尤其 `bnku1`/`upu1`） | 有一条静态没找到的运行时路径**确实**把 stills 段推给了消费者。**H2 成立**。 | 顺着 `bnk r0/r1` 与 `aplr` 的新 LR 找注入点——那就是照片带 look 的正确位置。 |
| **C** unit=1 不动，但 `aplr` 出现新 LR | 有新调用者，但它推的是 unit=0 的段（或还没走到推硬件）。 | 把那一行原样贴回来，按 LR 反查调用者。 |

**辅助证据**：`img pool=1 idx=…` 行里拍照池的 `unit` 是否变成 1、`sig` 是否被我们的 LUT 改过、
`stage +00`. 拍前拍后是否不同。以及“拍后 `apu1` 仍为 0 而 `apu0` 涨了很多” ⇒ 期间只有取景流量。

**为什么不能直接看总数**：持屏期间相机的显示链一直在构造/提交帧（真机 `frames=410/27.4 s`），
`ap_calls` 每帧都在涨。**“拍后 > 拍前”本身不是证据**；`unit=1` 才是。

---

## 6. 上机三步（照做）

1. **插卡开机**。菜单开在第 1 页（Interface）。屏幕是 NOVA 的冻结帧 + 菜单（不是实时取景）。
   用 ↓ 走到最后一行 **`Snapshot`**，按 **SET** → 提示行 `Snap BEFORE written`。
2. **直接按快门拍一张**。持屏期间相机照常拍（这是 `reports/lut-jpeg-test-2026-12-12.md` 的前提 1/3）。
   **不要按 Fn2、不要退出菜单**——那会走释放路径，把 LUT 段和探针一起还原掉。
   拍完再按一次 **SET** → 提示行 `Snap AFTER written`。
3. **退出并取日志**：Fn2 单按（navv19 行为）或菜单最后一页 `Exit NOVA`（带回读报告）。
   把卡插回电脑，读 **`a:\NAVINSTR.LOG`**、`a:\NOVAHOLD.LOG`（`instr=` 行给总账）。

> 任务原话里的“退出菜单/回 AWAY”在这一代载荷上**做不到**：BACK 就是释放（navv22 的唯一释放
> 路径），释放后本次开机不会再装钩。所以 before/after 必须**同一次持屏内**完成；直接按快门
> 是既有实践。若一定要看实时取景，只能先释放、再关机重插卡（那就不是同一次飞行了）。

**退出/回标准状态**：Fn2 单按、`Exit NOVA` 行、拔卡看门狗（约 2 s）、Fn2+AF/AE 2 s。
成功标志：屏幕 `Restored: OK`；`NOVAHOLD.LOG` 里 `restore=ok rbad=0 rel=0`，且三行
`site=0x0403E990:B088B510/B088B510`、`0x04046828:43F0E92D/43F0E92D`、
`0x040466C4:68028881/68028881`。兜底：关机拔电池 ≥2 分钟（所有站点都在 RAM）。

---

## 7. CFG 与卡

新增**一个**键：

| 键 | 默认 | 说明 |
|---|---|---|
| `LUTINSTR` | `0` | `0` = 不读、不写、不加行、不开日志文件（navv26 逐字节等价）。`1` = 装三个只读探针 + 菜单 `Snapshot` 行 + `a:\NAVINSTR.LOG`。**要求 `OSDOFF=0`**。 |

两张桌面卡（`mk_cards_navv29.py`）：

* **`GX9卡-拍照LUT仪表`**：`LUTINSTR=1 LUTHOOK=1 LUTSTR=4 REAL=0`，带**反相 `NOVALUT.BIN`**
  （2948 B，`Y'=63-Y`、Cb/Cr 恒等，sha256 `6cbcb8ad…9408`）。键位是默认值
  （`KEY_BACK=0x80 KEY_AFAE=0x400`），所以**单击 Fn2 = 普通释放**，2 秒硬退出需要真的两个键。
* **`GX9卡-navv29-全关`**：`LUTINSTR=0` 等全部新开关 0 —— 与 navv26 全关卡等价。

---

## 8. 构建与验证

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/navv29/build_navv29.sh
```

一条命令做：manifest/sha 硬约束 → 编译 → 两次链接逐字节一致 → 封印 → **129 条静态检查** →
**81 条等价** → **173 条仪表行为** → **父套件原文件（navv19..navv25）1923 条** → 生成两张卡
（含 unicorn 里起飞两张卡）。

```bash
# 单独复跑
python port/gx9/navv29/check_navv29.py --elf port/gx9/navv29/out/navv29.elf \
    --bin port/gx9/navv29/out/navv29.bin --sealed port/gx9/navv29/out/navv29.sealed.bin \
    --nm port/gx9/navv29/out/navanav.nm.txt
python port/gx9/navv29/test_navv29_equiv.py --bin out/GX9LDR_NAVV29.BIN \
    --parent out/GX9LDR_NAVV26.BIN
python port/gx9/navv29/test_navv29_instr.py --bin out/GX9LDR_NAVV29.BIN \
    --elf port/gx9/navv29/out/navv29.elf --nm port/gx9/navv29/out/navanav.nm.txt
sh port/gx9/navv29/run_parents.sh out/GX9LDR_NAVV29.BIN port/gx9/navv29/out/navanav.nm.txt
```

| 断言组 | 条数 | 证明什么 |
|---|---|---|
| `check_navv29.py` | 129 | 产物封印、copy map（只改了 5 个文件）、唯一释放路径、CFG 默认、装钩顺序、RAM 预算、**只读静态证明**、跳板/站点字、CPSR 死标志、日志格式、构建接线 |
| `test_navv29_equiv.py` | 81 | `LUTINSTR=0` == navv26：6 个场景 + 字面 `LUTINSTR=0` + leftover 还原（双向断言）+ 模块静默 |
| `test_navv29_instr.py` | 173 | 装钩/跳板、**三站点 × 两 unit 的寄存器/栈/内存全等**、写审计、按 unit 计数、LR 分类/环、**快照逐字段**、释放/回读、leftover/槽位收养、三种 fail-closed、LUT 钩组合 |
| 父套件（原文件） | 1923 | navv19 209/392/117/75 · navv20 157/73 · navv21 129/44/78/84/68 · navv22 150 · navv23 86 · navv25 144/117 |

---

## 9. 与 navv26 的关系（改了哪 5 个文件、其余逐字节相同）

| 文件 | 变化 |
|---|---|
| `nav_instr.c` / `nav_instr.h` / `nav_instr_relay.S` | **新增**：仪表本体（计数/记录/装钩/快照/释放） |
| `navanav.c` | +`LUTINSTR` 键与默认值、+装钩/释放/卸载接线、+`instr=` 日志行（只在 `LUTINSTR=1`）、+`instrleft=`（只在真还原时）、`stub_slot_is_free()` 接受仪表跳板 |
| `pages_v11.c` / `pages_v11.h` | 第 1 页多一行 `Snapshot`（只在 `LUTINSTR=1`；第 1 页 4→5 行） |
| `ui.c` | 该动作行的值列画 `SET`（和 `Exit NOVA` 同一规则） |
| `run_parents.sh` | 指向本目录产物（脚本，不参与固件） |
| 其余 64 个文件 | **与 navv26 逐字节相同**（check_navv29.py B 组逐文件核验，含行尾归一） |

`LUTINSTR=0` 时与 navv26 的**唯一**行为差别：入口处会**读**三个站点字，若有上一次仪表飞行
留下的**恰好本版 B.W 字**就写回原字（3 条 `gx9_code_write`，日志加一行 `instrleft=7`）。
干净相机/干净飞行：**0 读之外什么都没有**（连 `a:\NAVINSTR.LOG` 都不打开）。

---

## 10. 未证清单（真机未跑，别当成已验证）

1. **真机未跑**：以上全部是离线证据（真固件字节 + unicorn）。上机后先看 `verdict/instr/rel`。
2. **SMP 竞态**：计数器是 `ldr/adds/str` 的读-改-写（和 navv20 的 `g_lut3d_frames` 同一写法）。
   两核同时进同一个探针理论上可以丢 1 次计数；对“涨没涨”的判据无影响，但对精确计数要留 ±1。
   `bank` 的 `r3` stash 也是同一内存字，竞态时最坏恢复一个错误的 `r3`——而 `r3` 在续点已被
   函数自己覆盖，**不影响相机状态**。
3. **CPSR NZCV**：钩内会改（§3.2 已证死标志，未被任何被钩函数读取）。
4. **staging 消费**：`0x05EEE9FC` 的 64 B 只是快照；谁消费它、DMA 何时取走，未证。
5. **LR 环容量**：只保留前 8 个**不同** LR；第 9 个新调用者不会被记入环（`last_ap_lr` 仍会显示它）。
6. **槽位冲突**：`LUTINSTR=1` 不能与 `OSDOFF=1` 同时用（`instrst=0x85`）；这是设计选择，不是 bug。
7. **面板/真机 CFG 长度**：仪表卡 CFG 约 470 B（<512 B 上限）。

---

## 11. 交付物

| 路径 | 说明 |
|---|---|
| `port/gx9/navv29/` | 本目录（复制自 navv26；5 个文件改动 + 新增模块/检查器/套件/卡生成器） |
| `out/GX9LDR_NAVV29.BIN` | 封好印的载荷（GXLD + 40 B GX9S trailer） |
| `out/NOVALANG_NAVV29.BIN` | 语言包（navv19 的，逐字节相同；本版不加字符串） |
| 桌面 `GX9卡-拍照LUT仪表/` | 仪表卡（GX9LDR.BIN / NOVAHOLD.CFG / NOVALANG.BIN / NOVALUT.BIN / 怎么用.txt） |
| 桌面 `GX9卡-navv29-全关/` | 全关对照卡（== navv26 全关） |
| `reports/navv29-2026-12-12.md` | 正式报告（证据、断言、真机流程、未证项） |
