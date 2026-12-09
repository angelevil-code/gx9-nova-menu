# navv15 = navv14 + 崩溃熔断（FUSE）+ 安全模式（SAFE）+ 装前身份闸门（IDGATE）

> 2026-12-09 · 纯离线（固件镜像 / RAM dump / unicorn；不连相机、不写固件/卡）
> 产物：`port/gx9/navv15/` · `out/GX9LDR_NAVV15.BIN`（封尾 240,860 B） · `out/NOVALANG_NAVV15.BIN`
> 报告：`reports/navv15-2026-12-09.md`
> **未改动** navv14 及以下、`repo/`、`_todo.json`、`CURRENT.md`、其他卡包。

---

## 0. 一句话

navv14 的全部能力都在，但在**装第一个钩子之前**多了三道闸门：

1. **崩溃熔断**（`FUSE=1`，卡上 `A:\GX9BOOT.RUN`）：装钩前先写 `ARMED`，画出第一帧菜单后才写
   `READY`；连着 3 次"装了没活到 READY"（死机/断电）→ **一个钩子都不装**。
2. **安全模式**（`SAFE=1`，卡上 `A:\GX9SAFE.TXT`）：零钩子启动。
3. **装前身份闸门**（`IDGATE=1`）：固件版本字 / 机型串 `"DC-GX9"` / 刷机钩子字 / **这一飞要装的
   站点原值**，任一不符 → 不装。

三道闸门**默认全开**；三条任意一条拒绝时，**零桩写入、零字段写、零屏幕接管**——
这不是"我们小心"，是代码结构 + 测试断言两边都钉住的（§5）。

`FUSE=0 SAFE=0 IDGATE=0` 时与 navv14 **逐字节等价**（帧、日志归一化后、补丁字、写审计、卡文件）。

---

## 1. 为什么做（Muyky 审计的 P0）

`reports/muyky-audit-2026-12-09.md` §4.2 的三条 P0，逐条对照：

| 他们的做法（v5.2 `gx9_ldr.c`） | 我们原来的状态 | 本版 |
|---|---|---|
| `A:\GX9BOOT.RUN` 崩溃熔断，`fail_count>=3` 永久跳过 | **完全没有**：卡上有 `A:\GX9LDR.BIN` 就装钩 | §2 |
| DISP 按住 1 s 零钩子（`GB_SAFE`） | **没有** | §3（卡上文件版，更便宜、不依赖时序） |
| `gx9_fw_identity_ok()`：版本字 + 机型串 + 站点原值 | 只有站点三态，**没有版本/机型断言** | §4 |

> 他们用按键兜底；我们用卡上文件。两者不冲突：以后要加"按住 DISP"只需在 §3 的闸门里多一个
> 输入，不需要动状态机。

---

## 2. 崩溃熔断（FUSE）

### 2.1 卡上文件 `A:\GX9BOOT.RUN`（64 B 定长，小端）

| 偏移 | 宽度 | 字段 | 含义 |
|---|---|---|---|
| `+0x00` | u32 | `magic` | `"GX9F"` = `0x46395847`（字节 `47 58 39 46`） |
| `+0x04` | u16 | `ver` | 1 |
| `+0x06` | u16 | `boot_count` | 第几次开机（饱和在 0xFFFF） |
| `+0x08` | u16 | `fail_count` | 连续失败次数（饱和在 0xFFFF） |
| `+0x0a` | u16 | `stage` | 0=none / 1=ARMED / 2=READY / 3=REFUSED / 4=SAFE |
| `+0x0c` | u32 | `seq` | 尝试写状态的次数（单调） |
| `+0x10` | u32 | `crc32` | IEEE 802.3（zlib）覆盖 `+0x00..+0x0f` |
| `+0x14` | 0x2C | reserved | 每次写都清零 |

**为什么不是任务书里那组偏移（必须说清，否则就是"没照做"）。** 任务书写的是
`+0x00 magic "GX9F" + u16 ver / +0x04 boot / +0x06 fail / +0x08 stage /
+0x0a u32 seq / +0x0c u32 crc32（覆盖前 0x0c 字节）`。这组偏移**算术上不可能同时成立**，
两处硬冲突：

* magic 是 4 字节（`+0x00..+0x03`），`+0x04` 就是 `boot_count`，**u16 ver 没有位置**；
* `+0x0a u32 seq` 跨 `+0x0a..+0x0d`，**和 `+0x0c` 的 `crc32` 重叠**。

所以本版保留**字段顺序**（magic → ver → boot → fail → stage → seq → crc），用唯一自洽的打包：
ver 紧跟 magic，seq 挪到 `+0x0c`，CRC 挪到 `+0x10` 并覆盖它前面的全部 16 B。
`test_navv15_gate.py` 的 `FUSE_LAYOUT` 逐字节钉住这张表，`check_navv15.py` 钉住 `fuse.c` 里的
六个打包调用。**如果以后要按任务书的偏移读，请先解决上面两处重叠。**

### 2.2 状态机

```
            读文件（不存在 → 全 0；短/magic/ver/CRC/stage 不对 → 视为 fail=3）
                                   │
                    ┌──────────────┴───────────────┐
        上次 stage==ARMED              上次 stage==READY
        fail++（被电断/死机）          fail=0（活到菜单了）
                    └──────────────┬───────────────┘
                                   │ boot++（内存里，先不写盘）
                    ┌──────────────┴───────────────┐
              fail>=3                        fail<3
                 │                              │
       stage=3 写盘（best effort）      ★ 装第一个钩子之前 ★
       返回 REFUSE，refuse=fuse          stage=1 写盘 + 回读 64 B 全等
       一个钩子都不装                     │ 回读失败 → REFUSE（fail-closed）
                                          ↓
                                    install() 装钩子
                                          ↓
                              第一次成功 compose 出菜单帧
                                          ↓
                              stage=2 写盘、fail=0（READY）
```

要点（每一条都有测试）：

* **`ARMED` 的写盘在 `install()` 之前一行**（`navanav.c` 的 entry；`check_navv15.py` 钉源码顺序）。
  写完 `p_file_close`（= 这张卡 FS 能提供的 fsync；`gx9.h` 没有 `fs_sync`），然后**整份 64 B 回读
  比对**——"写返回成功但没落盘"（只读适配器、满盘、FAT 坏）必须能被抓住，这是 §3.3 的 fail-closed。
* **`READY` 的判据是"第一帧菜单画出来"**，不是"install() 返回 0"。`DRAW=0` 不画帧 → 不写 READY，
  下次开机会按"ARMED 没活到 READY"记一次失败（保守，且写在文档里）。
* **拒绝时把 stage 写成 3（REFUSED）**：熔断状态会一直留在卡上，直到有人删掉
  `A:\GX9BOOT.RUN`——这正是熔断该有的样子。
* **文件损坏按 `fail_count=3` 处理**（保守：不装），并把文件重写成合法的 `stage=3` 记录。
* **熔断状态在卡上，不在相机里**：换一张卡就是换一个计数器。
  **要验证熔断，必须用同一张卡连续开机**；插别的卡看到的是那张卡的计数。

### 2.3 恢复

熔断以后：把关机 → 删掉卡上的 `A:\GX9BOOT.RUN` → 再插卡。删除后第一次开机视为全新卡
（`boot=1 fail=0`），会重新 `ARMED`。也可以只把文件里的 `fail_count` 改小（CRC 要重算；
`mk_cards_navv15.py` 的 `fuse_bytes()` 就是现成的打包器）。

---

## 3. 安全模式（SAFE）、闸门优先级、写不进去怎么办

### 3.1 SAFE 文件

* 卡根存在 `A:\GX9SAFE.TXT`（内容**随意**，空文件也算；判据是 `fs_open` 成功）→
  **零钩子**，日志 `refuse=safefile why=0x32 stage=4`。
* `SAFE=0` 关掉这条；`FUSE` 仍照常生效。

### 3.2 闸门优先级

* **优先级：SAFE > FUSE > IDGATE。** 人放的卡上文件是明确指令，必须能压过卡住的计数器。
  但**熔断计数会先读、先记账**：卡上同时有 SAFE 文件和 `fail=2` 时，SAFE 拒绝仍然把
  `fail` 记成 3 并保留在文件里（写 `stage=4`），不会因为安全模式把证据清零。
### 3.3 熔断文件写不进去会怎样（fail-closed）

`fuse_arm()` 写盘之后会**整份 64 B 回读比对**；只要"写失败"或"写成功但没落盘"，就
**拒绝安装**（`refuse=fuse why=0x31`），一个固件字节都不写。三种情形都被 `G6` 测到：

| 情形 | 发现方式 | 结果 |
|---|---|---|
| 打开写模式失败（只读卡/写保护） | `p_file_write() < 0` | REFUSE，零固件写 |
| 写返回成功、数据没落盘（满盘/坏 FAT/假写） | 写完回读 64 B 不相等 | REFUSE，零固件写 |
| 整卡只读（连日志都写不了） | 日志写失败被吞 | 仍然 REFUSE（机器状态可证：漏斗原值、跳板槽 0xFF、零 store） |

代价：写保护/写不进去的卡从此**跑不了会装钩的载荷**——刻意的，因为"装一个没人能记账的钩子"
比"不装"危险得多。纯探针卡（`HOOK=0`）不受影响。

### 3.4 纯探针飞行不会被拒绝

* `HOOK=0`（纯探针飞行）**不会被任何闸门拒绝**：它本来就不装钩子，不可能把机器搞挂。
  但它会**只读**熔断文件并把 `boot=/fail=/stage=` 打进日志——这就是"熔断以后还能用探针卡取证"。

---

## 4. 装前身份闸门（IDGATE）

四条检查，按顺序，第一个不符的就是日志里的 `why=`：

| # | 检查 | 期望值 | why= |
|---|---|---|---|
| 1 | 固件版本字 u16 `@0x03F60002` | `∈ {0x0151, 0x0154}`（= 字节 `0x51` / `0x54`） | `0x33` |
| 2 | 机型串 `@0x03F1C020` 8 B | `"DC-GX9\0\0"`（`0x472D4344` / `0x00003958`） | `0x34` |
| 3 | 刷机钩子字 `@0x0407D030` | `∈ {0xFC5DF7FF(官方), 0xFFE6F621(我们 1.54)}` | `0x36` |
| 4 | **这一飞要装的**站点原值 | 见下表 | `0x35` |

**站点（只查这一飞真的会写的那几个，按 CFG 开关）：**

| 地址 | 原值（4 B） | 什么时候查 |
|---|---|---|
| `0x0480A442` 交换漏斗 | `404a70b5` = `0xB5704A40` | `HOOK=1`（安装时） |
| `0x041B5C2C` 键记录 BL | `fff790fa` = `0xFA90F7FF` | 仅 `MUTEKEY=2` |
| `0x03F6D5B4` UI recv 站点 | `adf22ffc` = `0xFC2FF2AD` | 仅 `UIHOOK=1` |

> 没有列进来的 `0x0407D030` 是**刷机钩子**，不是本载荷写的站点（见下一段）。

### 4.1 `"DC-GX9"` 在哪（自己搜的结果）

```
段      [03] program            文件 out/gx9_dec/03_program.bin
偏移    0x9C020                （该段内的文件偏移）
地址    0x03F1C020             （段基 0x03E80000 + 0x9C020）
内容    0x03F1C000 "Panasonic"
        0x03F1C020 "DC-GX9\0\0"
        0x03F1C040 "GX9__"
出现次数 整段 9,895,936 B 里 **恰好 1 次**；postboot1..5 里 0 次；
        唯一另一处在 14_eep_fix.bin（EEPROM 数据副本，不执行）
```

闸门读**固定地址**而不是开屏扫 10 MB：对这份固件来说"串在它唯一的位置上"与"串存在"是同一句话，
而且固定地址还能拒绝"别处抄一份"的伪造。

### 4.2 `0x0407D030` 为什么接受两个值（这是对任务书的**有意偏离**，必须写明）

任务书给的原值是 `fff75dfc`。但 `0x0407D030` 是**安装器**改的那条 `bl`：官方 1.51 是
`ff f7 5d fc`（`bl 0x0407C8EE`），**我们刷的 1.54 是 `21 f6 e6 ff`（`bl 0x03E9F000`）——
那正是把本载荷调起来的那条指令**（`reports/firmware-delta-1.54.md` §结果、
`reports/firmware-map-2026-12-09.md` §2.2）。如果硬要求 `fff75dfc`，**在我们自己的相机上每一飞都会
refuse**，等于发一块砖。所以闸门接受**两个已知字**、拒绝其它一切：

* 严格按任务书 → 真机 100% 拒绝（不可接受）；
* 完全不查 → 少一条身份证据；
* **两个已知值都认** → 既守住"只认已知镜像"，又能在 1.51/1.54 上正常工作。

`test_navv15_gate.py` 对两个值分别断言 `HOOKED`，对外来字 `0x12345678` 断言 `refuse=idgate why=0x36`。

---

## 5. "零写"是怎么保证的（结构 + 断言）

### 5.1 结构

`entry()` 里的顺序（`check_navv15.py` 的 G6 段逐条钉住）：

```
payload_verify → init_mem → ui_init → cfg_load
   → gate_eval()                 ← 三道闸门（只读卡文件 + 只读固件字）
        ├─ 拒绝 → st.why=…; verdict=REFUSE; log_entry(); return
        └─ 通过
   → lut3d_init / nav_store / gx9_smp_config / key_setup …（都是只读）
   → fuse_arm()                  ← 唯一一次卡写；写+回读失败就拒绝
   → install()                   ← 本载荷**第一次**固件写
   → …（UI/OSD/MUTE/LUT 钩子）
   → 第一次 compose() 出帧 → fuse_ready()
```

`install()` 是本载荷唯一的"装钩子"入口；闸门在它前面约 300 行。
`check_navv15.py` 断言：`cfg_load` < `gate_eval` < `fuse_arm` < `install()` < `compose()` < `fuse_ready()`，
并且 `cfg_load` 与 `gate_eval` 之间**没有任何** `gx9_code_write / p_poke8/16/32 / compose( / install(`。
另外断言 navv15 的 `gx9_code_write(` / `p_poke*` 调用点数量与 navv14 **完全相同**——本版没有新增写路径。

### 5.2 断言（每次拒绝都同时检查五件事）

`test_navv15_gate.py` 的 `refuse_case()` 对**每一次**拒绝断言：

1. 漏斗字仍是原值 `0xB5704A40`，104 B 跳板槽仍是全 `0xFF`，loader 槽未动；
2. 镜像窗口（0x6000 B）**零 store**；
3. **整段区域** store 审计：`0x00000000-0x00100000`、`0x03E00000-0x06220000`、
   `0x07D00000-0x08000000`、`0x09A00000-0x0A200000`、`0x10000000-0x10001000`
   里**一条 store 都没有**（唯一允许的写落在载荷自己的 1 MiB 镜像 + 栈窗口）；
4. 帧缓冲逐字节未变（`pre_fb` 快照）；
5. 日志 `verdict=REFUSE stub=0 composed=0 sitew=0`。

> 注：unicorn 里**不带范围**的 `UC_HOOK_MEM_WRITE` 会让本载荷在执行中报
> `UC_ERR_INSN_INVALID`（实测），所以审计用"逐区域范围内 hook"实现；这写在
> `navv15_harness.py` 的注释里，免得下一个人以为漏了全地址空间。

---

## 6. 配置与日志

### 6.1 新 CFG 键（默认全 1）

| 键 | 范围 | 默认 | 含义 |
|---|---|---|---|
| `FUSE` | 0/1 | **1** | `A:\GX9BOOT.RUN` 崩溃熔断生效 |
| `SAFE` | 0/1 | **1** | `A:\GX9SAFE.TXT` 存在即零钩子 |
| `IDGATE` | 0/1 | **1** | 装钩前做身份断言 |

`port/gx9/check_card_cfg.py` 的范围表已加这三个键（否则会被判"未知键"）。

### 6.2 新日志字段（只在三个开关至少一个非 0 时出现）

```
... seal=0 fuse=1 boot=1 fail=0 stage=1 refuse=- when=install verdict=HOOKED ...
```

* `fuse=` 配置开关；`boot=` 这次开机是第几次；`fail=` **记完上一次飞行之后**的失败数；
  `stage=` 卡文件的阶段（0 none / 1 ARMED / 2 READY / 3 REFUSED / 4 SAFE）；
* **`refuse=` 是唯一的原因码**：`-` / `fuse` / `safefile` / `idgate`；具体是哪一条看 `why=`：
  `0x31` fuse、`0x32` safefile、`0x33` 版本字、`0x34` 机型串、`0x35` 站点、`0x36` 刷机钩子字。
* 三开关全 0 时**一个字段都不打**（等价性测试因此成立）。
* 一次正常飞行日志会写两次：`when=install` 时 `stage=` 已经是 2（第一帧已经画出来了，
  `log_entry()` 在 compose 之后）；想观察 `stage=1` 请看**拒绝路径**（坏帧/像素守卫）或直接读卡文件。

---

## 7. 七条退出路径（`test_navv15_exits.py`）

| # | 路径 | 判定 | 钩子 | 熔断文件 | 固件写 |
|---|---|---|---|---|---|
| 1 | `fuse` | `refuse=fuse why=0x31` | 不装 | `stage=3` | **0** |
| 2 | `safefile` | `refuse=safefile why=0x32` | 不装 | `stage=4` | **0** |
| 3 | `idgate` | `refuse=idgate why=0x33..0x36` | 不装 | 不写 | **0** |
| 4 | 帧预算 | `verdict=HOOKED-THEN-RELEASED rel=0` | 装→还原 | `stage=2` | 跳板槽 + 漏斗 |
| 5 | BACK | 同上 | 装→还原 | `stage=2` | 跳板槽 + 漏斗 |
| 6 | 坏 record | `verdict=REFUSE why=0x14` | 不装（install 之前） | 不写 | **0** |
| 7 | 像素守卫 | `verdict=REFUSE why=0x16` | 装→还原 | `stage=1`（下次记 1 次失败） | 跳板槽 + 漏斗 |

路径 4/5/7 的"固件写"用审计核对到**地址级**：只允许 `0x03E9F098..+103`（跳板）和
`0x0480A442..+3`（漏斗）；帧缓冲与 record 的写不计（前者是 compose，后者是 `hook_swap` 把同一个
索引写回去，都是机制本身）。

---

## 8. 构建 / 测试 / 卡

```sh
sh port/gx9/navv15/build_navv15.sh        # 编译→链接→封尾→自检→测试→出三张卡
python -B port/gx9/navv15/test_navv15_gate.py  --bin port/gx9/navv15/out/navv15.sealed.bin
python -B port/gx9/navv15/test_navv15_exits.py --bin port/gx9/navv15/out/navv15.sealed.bin
python -B port/gx9/navv15/test_navv15_equiv.py --bin port/gx9/navv15/out/navv15.sealed.bin \
                                               --navv14 out/GX9LDR_NAVV14.BIN
```

| 套件 | 断言 |
|---|---|
| `check_navv15.py`（navv14 的 117 条全保留 + navv15 新增 115 条 pin） | **232** |
| `test_navv15_gate.py`（三闸门 / 崩溃循环 / 损坏 / 写失败 / 默认值） | **494** |
| `test_navv15_exits.py`（七条退出路径） | **59** |
| `test_navv15_equiv.py`（navv15 vs navv14，四场景 + 反控） | **77** |
| `test_lut3d_pack.py` / `test_lut3d_hook.py`（继承，未改） | 39 / 91 |
| navv12 / navv11 release guards | 57 / 51 |

navv15 自有断言 **862 条**（232+494+59+77），全部 0 失败。

### 8.1 三张卡（桌面）

| 卡 | CFG |
|---|---|
| `GX9卡-navv15-全功能` | `OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1 UIHOOK=1 UIQ=1 LUTHOOK=1 FUSE=1 SAFE=1 IDGATE=1` |
| `GX9卡-navv15-零写` | `REAL=0 P9REAL=0 P23L1=0 MUTEKEY=0 LUTPROBE=0 LUTHOOK=0 UIHOOK=0 UIQ=0 FUSE=1 SAFE=1 IDGATE=1` |
| `GX9卡-navv15-熔断测试` | 同全功能 + 卡上预置 `GX9BOOT.RUN`（`fail_count=3`、`stage=0`） |

三张卡都过 `check_card_cfg.py`，并且在 unicorn 里各飞了一次（`mk_cards_navv15.py` 的
`verify_cards()`）：

* 全功能 → `verdict=HOOKED refuse=- fuse=1`，熔断文件 `stage=2`；
* 零写 → `HOOKED`，**派发器 0 次调用、镜像窗口 0 次 store**（"零写"是量出来的，不是说的）；
* 熔断测试 → `REFUSE refuse=fuse why=0x31 fail=3 stage=3`，**零固件 store**。

> `熔断测试` 卡预置文件的 `stage` 故意是 0（NONE），这样拒绝只可能来自 `fail_count=3`，
> 而不是"文件里也写了 stage=3"。拒绝之后文件会被改写成合法的 `stage=3`。

---

## 9. 与 navv14 的等价性（`FUSE=0 SAFE=0 IDGATE=0`）

`test_navv15_equiv.py` 同时启动 navv15 与 navv14 的封尾镜像，同一份 CFG、同一串按键，比五样：

| 维度 | 结果 |
|---|---|
| E1 冻结帧缓冲 0x384000 B | **逐字节相同**（4 个场景） |
| E2 日志 | **两处归一化后逐字节相同**，且两处都断言了来源 |
| E3 固件补丁字（漏斗 / OSD / MUTE / UI / LUT / 跳板首字） | **逐字相同** |
| E4 写审计（镜像窗口每一次 store） | **逐条相同** |
| E5 卡上文件集合 | 相同，且**都没有** `A:\GX9BOOT.RUN` |

E2 的两处归一化（不是"允许差异"，是"断言差异恰好是这两处"）：

1. `gxld=0x…` 是每个镜像自己的大小字（navv15 大 ~2 KiB）；
2. `cfg=N` 是 payload **认得的** CFG 键数；navv14 不认识 `FUSE/SAFE/IDGATE`，
   所以 navv15 恒为 `N+3`——测试断言 `navv15_cfg == navv14_cfg + 3` 之后才屏蔽这个数字。

反控：把 `FUSE=1` 打开，断言日志**确实不同**（`fuse=1` 出现 / 熔断文件被创建），
而**像素仍然相同**。否则上面那两条归一化就是在掩盖差异。

---

## 10. 未证 / 边界

* **真机没跑过**：所有结论来自固件字节、RAM dump、unicorn。熔断文件在真机 FAT 上的
  读/写/回读行为**未证**（离线只证逻辑与模拟器一致）。
* **跨卡不共享计数器**：熔断状态在卡上，换卡即换计数。同一张卡连续开机才算数（README §2.2）。
* `READY` 的写失败**不拒绝**正在跑的飞行（屏幕已经接管了），代价是下次开机多记一次失败。
* `DRAW=0` 的飞行永远不写 `READY` → 下次开机会记一次失败（保守，刻意如此）。
* 站点已被**我们自己**的 B.W 占着（上次 release 没写回）时，IDGATE 会因为"不是原值"而拒绝。
  幂等恢复路径是**关机再开机**（RAM 补丁随断电消失）。
  navv14 的 `install()` 本来有 adopt 路径，但本版闸门按任务书"逐字节相符"从严，属于有意取舍。
* `IDGATE` 的四个地址都是固定地址读取；在本相机上段一定映射，但**在别的机型上可能直接取指异常**
  ——那也是一种 fail-closed（异常 → 相机重启 → ARMED 被记一次失败）。
* `soft` 一致性：`SEL` 等 navv14 的旋钮没有改动；本版只加了一个 CFG 块和两个模块。
