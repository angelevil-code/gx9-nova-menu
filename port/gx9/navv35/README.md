# navv35 — navv31 + 三个 LUT 开机修复：**第一次开机就看见 LUT**

> 2026-12-12 · 交付目录 `port/gx9/navv35/` · 发布物 `out/GX9LDR_NAVV35.BIN`（271 364 B，
> sha256 `7856a7c0…4cca8bb18b6f`）
> 基线：**navv31**（`out/GX9LDR_NAVV31.BIN`，sha256 `eb515cc6…56dd20e0b`）**整目录复制**而来；
> 编译源码只改 6 个文件。navv2..navv31、`repo/`、`_todo.json`、`CURRENT.md`、`verify_all.sh`、
> 其他卡包一个字节都没改（构建对受保护树 + 35 个已发布 BIN 做前后 sha256 校验）。
> **真机未跑**：结论来自真固件字节的门闸仿真（A）、真 BIN 的 unicorn（A）、源码（A）；未证项见
> `reports/navv35-2026-12-12.md` §9。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 这一版做什么？ | 把"**第一次开机看不到 LUT，重新开机才有**"的根因修掉：F1 签名每趟换一次（强制首帧重传）、F3 日志打 section 真值 + 开机信标、F4 给用户一个"载荷到底跑没跑"的一眼判据（品红点）。 |
| 根因是什么？ | 固件门闸 `0x0403E87E`：mode=7 且模式表 `0x05ECE76C[unit]` 已经是 7 时，**只有签名与影子 `0x06359738[unit*8]` 不同才上传**。navv31 每趟写同一个固定 serial，一旦固件认为"已经装过"，450 次全被丢弃。 |
| 修法？ | `lut3d_init()` 先读两个 unit 的影子，把卡表 serial 的**低 24 bit** 换成这一趟的 nonce，并保证与两个影子都不同（撞上就 +1）。只动 byte0..2，`'L'`/`u16@4`/`"3L"` 全部保留。签名由 `cfg.away` 武装：AWAY=0 时连影子都不读，serial 与 navv31 完全相同。 |
| AWAY=0 还是 navv31 吗？ | **是**，逐字节（帧 / store 审计 / 站点字 / 卡文件 / I/O 计数；LUT 场景连 section 字节和签名都相同），`test_navv35_equiv.py` 14 场景 **188 条**。唯一允许的差异是 F3 **明确要求**的日志字段（详见报告 §7.2）。 |
| 断言多少条？ | 本版新增 **684 条**（静态 175 + 等价 188 + LUT boot 81 + AWAY 145 + Fn2 41 + 两张卡 54）；navv19..navv26 父套件 15 个、**原文件未改**跑在本 BIN 上（约 **2 220 条**，全绿）。 |
| 上机一句话？ | 插桌面 `GX9卡-navv35-反相`：**第一次开机**取景就应整幅反相，右上角有一个很小的品红点；点 Fn2 进菜单、再点回取景、按住 2 s 退出。 |

---

## 1. 两张卡（桌面，直接拷到 SD 卡根目录）

| 卡 | CFG | 应该看到什么 |
|---|---|---|
| `GX9卡-navv35-反相` | `AWAY=1 LUTHOOK=1 LUTSTR=4 AWAYDOT=1 REAL=0` + 反相 `NOVALUT.BIN` | **第一次开机**取景整幅反相；右上角有 2×2 品红点；相机 OSD 照常；Fn2 进/出菜单、长按 2 s 退出 |
| `GX9卡-navv35-反相-无点` | 同卡，唯一差别 `AWAYDOT=0` | 画面同样反相，**没有点**——用于把 F4 的"点"单独验证一次 |

两张卡各 5 个文件：`GX9LDR.BIN`（271 364 B）、`NOVAHOLD.CFG`（496 B）、`NOVALUT.BIN`
（反相表 2 948 B，serial `0x5449564E`）、`NOVALANG.BIN`（navv19 语言包 75 008 B）、`怎么做.txt`。
8.3 安全名、无子目录（PAYLOAD-RULES 6）。

---

## 2. F1：签名怎么算（一页版，完整推导见报告 §3）

```
签名 8 字节：  low24(serial) | 'L' | (0x5800|serial>>24) | "3L"
               sig[0..2]        sig[3]  u16@4（字节 4/5）      u16@6（字节 6/7）
比较器 0x0423C628 只看：byte0..2、u16@4、u16@6（byte3 被忽略）

navv35 在 lut3d_init() 里：
  1) 读影子 shadow[0]、shadow[1]（0x06359738 + unit*8，各 8 字节）
  2) nonce = mix(p_ticks())            // 每趟只算一次；mix 见报告 §3.2
  3) low24 = (card_serial & 0xFFFFFF) ^ (nonce & 0xFFFFFF)
  4) while 候选签名与 shadow[0] 或 shadow[1] 在比较位上相等:
         low24 = (low24 + 1) & 0xFFFFFF        // 最多 3 次
  5) serial = (card_serial & 0xFF000000) | low24    // 高字节（rung/身份）一个 bit 都不动
```

为什么"一定"有效：**先读影子再定签名**。影子是固件"上次上传的签名"，所以候选与它相同就 +1
直到不同——与 p_ticks 是否抖动无关。每趟不同则是额外收益：真机上 `p_ticks()` 有毫秒级抖动；
即便完全一样，也会因为上一趟把影子改掉而在"原值 / +1"之间交替（测试 L3/L4 用固定 clock 复现）。

**武装规则**：`entry()` 在 LUT 初始化前调用 `lut3d_set_nonce(cfg.away)`。交付卡 AWAY=1 → 全开；
AWAY=0 → 不读影子、nonce=0、serial 与 navv31 完全相同（`lutshadowok=0`、`lutnonce=0` 可查）。

---

## 3. F3：日志真值 + boot beacon

旧日志的 `lutflags=0x07 lutmode=7` 是**编译期常量**（`LUT3D_FLAGS_FULL`/`LUT3D_MODE_CUSTOM`），
不能证明 section 被写/被读。navv35：

| 字段 | 含义 |
|---|---|
| `lutflags=` / `lutmode=` | kind1 slot0 的**现读值**（0x07/7 = 我们写的；0/0 = 没写） |
| `lutunit=` | section 的 unit 字（门闸按它选影子） |
| `lutsig=` | 这一趟**将要写**的 8 字节签名（nonce 已含） |
| `lutshadow=` | init 读到的该 unit 影子（上一趟"已装"的签名） |
| `lutshadowok=` | 1 = 两个 unit 都读到了；0 = 未武装或地址异常 |
| `lutnonce=` | 这一趟的 nonce 种子 |
| `lutnstep=` | 撞影子后 +1 的次数（0/1/2） |
| `lutlr0=` | **第一次** apply 的 LR（`0x0403F322`=dispatcher / `0x0403E07A`=fixed-image） |
| `t_install_ms=` | `install()` 开始时的 `p_ticks()`；0 = 这一趟没到 install |

**boot beacon**：AWAY 卡在 `cfg_load()` 之后、所有门/install 之前写一行
`… when=boot … t_boot_ms=… away=1 luthook=1 …` 到同一个 `a:\NOVAHOLD.LOG`。日志是截断写，所以
正常航班会再写 install/final 行把它覆盖；现场证据是 **I/O 计数（AWAY=1 是 2 次写，navv31 是 1 次）**，
而"跑到 cfg_load 之后死掉/掉电"的航班，卡上留下的就是这一行。AWAY=0 卡不写 beacon（等价性要求）。

---

## 4. F4：AWAYDOT 对照（navv31 已有，本轮交付卡启用）

`AWAYDOT=1` 时在 back buffer 右上角画 2×2 个 `0xFF00FFFF`（每帧 4 个 store，无缓存操作、无调用）。

| 画面 | 含义 | 下一步 |
|---|---|---|
| 反相 + 有点 | 正常 | 收工 |
| 没反相 + 有点 | 载荷在跑，LUT 写入被门闸/路径丢弃 | 抄 `lutsig/lutshadow/lutflags/apfix` |
| 没反相 + 没点 | 载荷没跑到 install | 看重启后日志是否有 `when=boot`；换卡重试 |

验证：`AWAYDOT=1` → FB 窗口恰好 4 个像素字变化、4 个审计 store、`awaydots=` 增长；`=0` → 0 变化。
两种情况下 `suppressed=0`、交换真实发生（L11）。

---

## 5. 验证（本目录的套件；`sh build_navv35.sh` 全跑）

| 套件 | 条数 | 断言什么 |
|---|---:|---|
| `check_navv35.py` | 175 | 6 个文件变了；7 个必须不动的函数体逐字节同 navv31；F1 地址/nonce/只动低 24 bit/比较规则；F3 真值与 8 字段；beacon 位置与 AWAY-only；F4；释放路径唯一；boot 顺序；RAM/槽位；relay 零栈 + first-LR latch |
| `test_navv35_equiv.py` | 188 | **AWAY=0 与已发布 navv31 BIN 逐字节等价**（14 场景；帧/store/站点字/卡文件/I/O；E11 的 section 含签名也相同） |
| `test_navv35_lutboot.py` | 81 | **F1 门闸仿真**：真固件 `0x0403E87E` 逐条执行，修复前"影子=签名→不传"、修复后"签名不同→上传"（unit 0/1、比较器字段规则、影子命中 +1、连续开机、nonce 公式复算）；F3 真值/8 字段/lutlr0/beacon 写次数；F4 点；释放幂等 |
| `test_navv35_away.py` | 145 | navv31 的 AWAY/Fn2 语义原样（直通不抢屏、装机武装、一次按下进菜单、长按 `Restored: OK`、两缓冲、信标、菜单改强度、UNINSTALL 优先…） |
| `test_navv35_fn2.py` | 41 | 检测器：按下沿 / 位判定 / 去抖 / 松开不是事件 / 长按 |
| `mk_cards_navv35.py` | 54 | 两张卡各启动一遍（HOOKED/pass、LUT 武装、F1/F3 字段、F4 点有/无、Fn2、长按、还原） |
| `run_parents.sh` | ≈2 220 | navv19..navv26 的 15 个父套件，**原文件未改**（含 navv20 probe、navv21 menu、navv23 guard、navv25 probe、navv26 三件套） |

**刻意不跑的**：navv28 的 `test_navv28_away.py` / `test_navv28_equiv.py`（navv31 已注明原因，navv35
沿用）；navv31 的 `test_navv31_rootcause.py`（navv28-vs-navv31 的 Fn2 负对照；navv35 不改 Fn2，
其结论由本目录的 AWAY/Fn2 套件原样覆盖）。理由写在 `run_parents.sh` 与报告 §8，不是漏跑。

---

## 6. 上机判据（10 分钟）

1. **插 `GX9卡-navv35-反相` → 开机 → 什么都别按，等 20 秒**，盯住取景。
2. **第一次开机**就应当：整幅反相（白纸变黑）+ 右上角小点。→ F1/F4 一次通过。
3. 若**有点、不反相**：抄日志 `lutsig= lutshadow= lutflags= apfix= lutf=` —— 载荷在跑，LUT 没被消费。
4. 若**没点**：先看 `NOVAHOLD.LOG` 是否有 `when=boot`（载荷跑到了、没到 install），否则按旧 M1
   流程查卡/读卡。
5. **关机（按电源开关，别热拔卡）→ 再开一次**，比较两趟日志：`lutshadow=` 应等于上一趟的
   `lutsig=`（这直接证明影子跨软关机保留，报告 §9-1）。
6. 想单独验 F4：换 `GX9卡-navv35-反相-无点`，画面应一样反相、但**没有点**。

---

## 7. 未证清单（真机才能回答，详见报告 §9）

| # | 未证 | 怎么证 |
|---|---|---|
| 1 | 影子/模式表是否软关机后保留 | 两趟日志：第 2 趟 `lutshadow=` == 第 1 趟 `lutsig=` |
| 2 | 真机 `p_ticks()` 两趟是否不同 | 比较两趟 `lutnonce=`/`lutsig=`（不同=软保证生效；相同也不影响正确性） |
| 3 | 第一次开机是否真的反相 | 插交付卡计时看画面（预期 4–6 s 内） |
| 4 | 品红点在真实面板/stride 上是否可见 | 有点=载荷在跑（画在 back buffer，可能闪） |
| 5 | 门闸真机行为 | 离线 A；真机可先用旧 navv31 卡复现 M2 |
| 6 | `t_install_ms=` 真机量级 | 日志（预期 4 000–6 000 ms） |
| 7 | 非 AWAY 菜单 LUT 卡是否也撞门闸 | `LUTHOOK=1 AWAY=0` 卡连开两次看 `lutnstep=` |

---

## 8. 复现命令

```bash
cd port/gx9/navv35
sh build_navv35.sh                     # 全链：构建 + 静态 + 等价 + LUT boot + AWAY + Fn2 + 父套件 + 证据 + 卡
python -B test_navv35_lutboot.py --bin out/navv35.sealed.bin --nm out/navanav.nm.txt \
        --parent ../../out/GX9LDR_NAVV31.BIN
python -B test_navv35_equiv.py --bin out/navv35.sealed.bin --parent ../../out/GX9LDR_NAVV31.BIN \
        --parent-nm ../navv31/out/navanav.nm.txt
python -B check_navv35.py --elf out/navv35.elf --bin out/navv35.bin \
        --sealed out/navv35.sealed.bin --nm out/navanav.nm.txt --disasm out/navanav.disasm.txt
python -B mk_cards_navv35.py --force   # 重建桌面两张卡
```

产物：

| 文件 | 值 |
|---|---|
| `out/GX9LDR_NAVV35.BIN` | 271 364 B，sha256 `7856a7c00d738a5139526e76fcef49e7a83b9a0998d441b2b26d4cca8bb18b6f` |
| `out/NOVALANG_NAVV35.BIN` | 75 008 B（= navv19 的语言包，sha256 `7a5365dd…51fc1f`） |
| 桌面 `GX9卡-navv35-反相` | `AWAY=1 LUTHOOK=1 LUTSTR=4 AWAYDOT=1` + 反相 NOVALUT |
| 桌面 `GX9卡-navv35-反相-无点` | 同卡，`AWAYDOT=0` |

---

## 9. 目录里的文件说清楚

| 文件 | 作用 |
|---|---|
| `build_navv35.sh` | 唯一构建入口：编译/链接/封包/确定性双链/静态检查/四套本版套件/父套件/boot 证据/两张卡/受保护树前后校验 |
| `check_navv35.py` | 静态检查（175 条） |
| `check_cfg_navv35.py` | 本版卡片 CFG 检查（profile `lutdot`/`lutoff`/`main`/`off`） |
| `test_navv35_equiv.py` | AWAY=0 与 navv31 的等价（188 条） |
| `test_navv35_lutboot.py` | F1 门闸/F3/F4/释放（81 条） |
| `test_navv35_away.py` / `test_navv35_fn2.py` | navv31 的 AWAY / Fn2 语义回归（145 + 41 条） |
| `mk_cards_navv35.py` | 两张桌面卡 + unicorn 启动验证（54 条） |
| `navv35_harness.py` | 本版 unicorn 机器（+ 影子页 0x06359xxx，`plant_shadow()`） |
| `run_inherited.py` | 父套件跑在本 BIN 上；懒映射 F1 影子页（不干扰父机器自己的大窗口映射） |
| `run_parents.sh` | 15 个父套件（navv19..navv26 原文件未改） |
| 源码 | `navanav.c`、`lut_hook.c/.h`、`lut3d_lite.c/.h`、`lut_relay.S`（其余 63 个编译源文件与 navv31 逐字节相同） |
