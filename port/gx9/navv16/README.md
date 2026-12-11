# navv16 — navv15 + 重做的崩溃熔断（双槽 / 失败账本 / 显式复位）

> 2026-12-09 · 交付目录 `port/gx9/navv16/` · 发布物 `out/GX9LDR_NAVV16.BIN`
> 父版本 navv15（`out/GX9LDR_NAVV15.BIN`，sha256 `ce622620…31bf`，只读输入）
> 唯一新增的行为是**熔断**：navv16 的 SAFE / IDGATE / 菜单 / 钩子 / 日志与 navv15 相同；
> `FUSE=0 SAFE=0 IDGATE=0` 时与 navv14 逐字节等价（`test_navv16_equiv.py` 93 条断言）。

---

## 0. 先看结论

navv15 的熔断被红队证明有四个必须修的缺陷（`reports/redteam-fuse-2026-12-09.md`）：

| 缺陷 | navv15 的行为 | navv16 的行为 |
|---|---|---|
| **A3b/A3c** 唯一副本被 truncate | 一次**代码自己检测到并拒绝**的写失败 → 卡上 0 B → 下一飞 CORRUPT → `fail=3` → **永久拒绝**；A3c 第一飞其实已画出菜单 | 128 B 双槽，写不活跃槽；写失败 → 本轮不装，**旧槽仍是完整记录**（open 失败时逐字节不变）；即使撕裂到两槽全失，也只 CORRUPT **一次安全空飞**，随即自动重置，下一飞正常。**不再有永久锁死。** |
| **A8** ARMED 无可证明的 fsync | `fs_close` 返回值被丢弃，回读走同一 FS | `p_file_write()` 把 `fs_close` 失败当写失败（`-4`）；每次提交回读**全部 128 B 逐字节比对**；每槽 +0x3c 有"最后写入"的封口字。真机掉电原子性仍**未证**（见 §9）。 |
| **#4** `DRAW=0` 自锁 | 永不写 READY → 3 次正常开机后第 4 次拒绝 | `DRAW=0` **完全不参与熔断**：`fuse=skipped why=nodraw`，不读不写熔断文件，连开 5 次不自锁。 |
| **CORRUPT 处置** | 0 B/坏 CRC 直接当 `fail=3`，写 `stage=3` | 两槽都无效 → 本轮不装（安全），**立刻重置为全新记录**（`fail=0,stage=0,seq++`）+ 账本追加 `0xFFFF`；**不写永久拒绝标记**。 |

用户视角最重要的三条：

1. 熔断触发后**不需要读卡器、不需要删文件**：卡根放一个 `GX9FUSE.RESET`，再开机即可。
2. 拒绝日志**一定**带一行可照做的指示：`refuse=fuse reset=put GX9FUSE.RESET on card`。
3. 一次 I/O 写坏**不再**把这张卡永久变成"没有载荷"；最坏代价是一次安全空飞。

---

## 1. 与 navv15 的关系

```
navv15（只读输入）                navv16（本目录）
├─ fuse.c 64 B 单槽        →      fuse.c 128 B 双槽 + A:\GX9FAIL.LOG + A:\GX9FUSE.RESET
├─ fuse.h                 →      fuse.h 新契约
├─ plat_gx9.c 丢弃 close    →      plat_gx9.c：-2 open / -3 read|write / -4 close
├─ navanav.c 闸门           →      navanav.c：DRAW=0 跳过；拒绝零卡写；新 why=0x37..0x3b；
│                                 日志 fslot=/flog=/fcorrupt=；复位指示行
└─ 其余全部                 →      逐字节相同（idgate / 菜单 / 钩子 / 页模型 / 语言包）
```

- navv15 及以下、`repo/`、`_todo.json`、`CURRENT.md`、其他卡包**均未改动**；`verify_all.sh` 未改。
- 9 个已发布 BIN（navv2..navv10、novahold/novanav 五个）+ navv11..navv15 的 sha256 在构建前后
  各校验一次（`build_navv16.sh`）。
- 语言包：`out/NOVALANG_NAVV16.BIN` = navv15 的语言包（75008 B，
  `7a5365dd…fc1f`），navv16 没有新增界面字符串。

---

## 2. 卡上持久化格式

所有状态都在卡上，**相机里不写任何闪存/NVRAM**。三个文件都只在 `FUSE=1` 时使用。

### 2.1 `A:\GX9BOOT.RUN`：128 B = 两个 64 B 槽

```
槽 A: +0x00..+0x3f        槽 B: +0x40..+0x7f
每槽（小端）:
  +0x00  u32  magic      "GX9F" = 0x46395847
  +0x04  u16  ver        2（navv15 的 64 B 文件是 ver 1，只读兼容）
  +0x06  u16  boot       开机计数，饱和 0xFFFF
  +0x08  u16  fail       持久化的失败计数（账本的缓存/下限）
  +0x0a  u16  stage      0 none / 1 ARMED / 2 READY / 3 REFUSED(旧) / 4 SAFE(旧)
  +0x0c  u32  seq        每次提交 +1（单调，允许回绕）
  +0x10  u32  crc32      IEEE(zlib) over +0x00..+0x0f
  +0x14..+0x3b           0
  +0x3c  u32  seal       IEEE over +0x00..+0x3b，**最后写入**
  +0x40..+0x7f           0（槽 B 的同一布局从 +0x40 起）
```

**读**：两槽都验 `magic/ver/stage/crc32/seal`，取 `seq` 大的有效槽（相等取 A）。
只有两槽都无效才算 CORRUPT。
`seal` 的作用：一次撕裂写如果在写到最后 4 B 之前停下，`seal` 是 0，槽无效；
所以"刚好写到 CRC 字段"的半截槽不会冒充完整记录（navv15 的 64 B 布局没有这个能力）。

**写**（`f_commit()`）：
1. 当前有效槽（`f_slot`）原样抄进 128 B 镜像；
2. 新记录放进**另一个槽**（`target = f_slot ^ 1`；无有效槽时写 A）；
3. 一次 `p_file_write()` 写 128 B；
4. `p_file_read()` 回读 128 B，**逐字节比较**；`p_file_write` 内部已把
   `fs_write` 短写（`-3`）和 `fs_close` 失败（`-4`）判为失败。
5. 只有回读完全一致才更新 `f_slot`/`f_slotbuf`；否则 `FUSE_WR_FAIL`。

**复位/自愈**时（`both=1`）把同一份全新记录写进两个槽。

### 2.2 `A:\GX9FAIL.LOG`：只追加的失败账本

```
每行 16 B（小端）:
  +0x00 u32 seq    这条失败属于哪一份 ARMED 记录（复位行的 seq = 新记录的 seq）
  +0x04 u16 code   0x0001 = "装了钩但没到 READY"；0xFFFF = 复位标记
  +0x06 u16 pad    0
  +0x08 u32 crc32  IEEE over +0x00..+0x07
  +0x0c u32 zero   0
```

- 账本没有原地追加能力（`fs_open(mode=1)` 会截断），所以实现是"读旧内容 + 追加一行 + 整文件
  写回 + 回读比对"；**逻辑上只追加，已有行永不改写**（复位也是追加，不是清零）。
- 一行只有在回读逐字节一致后才算数。**追加失败 = 不计数 + 本轮不装钩**，不是"永久拒绝"。
- 同一份 ARMED 记录（同一个 `seq`）最多被记一次；`seq` 让记账幂等，所以 IDGATE 拒绝、
  写失败、连续多次开机都不会把同一次崩溃重复计费。
- 文件上限 256 行（4096 B）。满了先压缩（保留最后一条 RESET + 最近 3 行）再追加；
  压缩不会丢掉"最近 3 次失败"的判据。
- 坏 CRC 的行、撕裂的尾行、非 16 B 的尾巴一律忽略（不计数）。
- 删除 `GX9FAIL.LOG` 等价于删掉账本证据；记录里的 `fail` 仍会生效（见 3.2 的 max），
  但 `fail` 的最大来源被删掉后，最坏情况下等于一次"手动恢复"——与 navv15 删
  `GX9BOOT.RUN` 同级，属于"能写卡的人本来就能绕过"的固有边界（§8）。

### 2.3 双槽的诚实边界（必读）

这个 FS **没有 `fs_sync`，且 `fs_open(mode=1)` 会截断整个文件**（`PAYLOAD-RULES` 8，真机实测）。
因此"写一个槽"在物理上仍然是"一次 128 B 的截断写"：

- 撕裂/掉电发生在**第 64..128 B**：第一个槽完整（要么是保留下来的旧记录，要么是新记录），
  另一个槽半截 → 读有效槽，**不丢状态**。
- 撕裂/掉电发生在**第 0..64 B**：文件短于 128 B，两槽都可能读不出 → CORRUPT。
  navv16 对此的处置是 §4：**一次安全空飞 + 自动重置**，不是永久拒绝。
- 所以"任何时刻至少有一个槽是完整记录"在**逻辑/读侧**成立；在**物理掉电瞬间**，本 FS 的
  truncate 语义使"两槽同时丢失"仍有可能。我们不把它宣传成"原子提交"。

真正的原子替换需要 `fs_rename` 或 `fs_sync`，这个 SDK 两者都没有；本设计是在现有 API 下
能做到的最强版本，剩余的物理窗口用"CORRUPT 自愈"兜底。真机未证（§9）。

### 2.4 `A:\GX9FUSE.RESET` 与 `A:\GX9FUSE.RESET.DONE`

- 卡根存在 `GX9FUSE.RESET`（内容任意，**空文件也算**）时，下一次**要装钩**的开机执行复位：
  1. 两槽都写成全新记录（`fail=0, stage=0, boot=0, seq=旧 seq+1`）；
  2. 账本追加一行 `code=0xFFFF, seq=新 seq`（旧历史保留）；
  3. "改名"为 `GX9FUSE.RESET.DONE`：读出原内容 → 写 `.DONE` → 回读确认 → `fs_remove(RESET)`。
     这个 FS 没有 `fs_rename`，所以是 copy + delete。
  4. 然后这一飞正常过闸门、正常 ARM/READY。
- 任何一步失败（记录写不进/账本写不进/.DONE 写不进/删不掉 RESET）→ **本轮不装钩**，
  保留 `GX9FUSE.RESET`，日志 `refuse=fuse why=0x3b`，下一飞重试。绝不"半复位后照常装钩"。
- `.DONE` 存在时**不会**再次复位；用户想再复位就再放一个新的 `GX9FUSE.RESET`。
- 复位是幂等的：连放两次、或 `.DONE` 已存在时再放，都只是再写一次新记录 + 一行 0xFFFF。

---

## 3. 状态机与判定

### 3.1 一次 `entry()` 里的顺序（`navanav.c`）

```
payload_verify → init_mem → fuse_reset()（内存清零） → ui_init → cfg_load
→ gate_eval()                         ← 只读；SAFE > FUSE > IDGATE
    fuse_probe(1):
      读记录（absent=FRESH / readerr=READERR / 两槽无效=CORRUPT / 有效=OK）
      读账本（absent=0 行 / readerr=READERR）
      RESET 文件存在 → 执行 §2.4 的复位
      CORRUPT → 写双槽全新记录 + 账本 0xFFFF → 本轮 refuse
      fail_eff = max(record.fail + (stage==ARMED), 账本自上次 RESET 的失败行数)
      boot++
  SAFE 文件 → refuse=safefile（零卡写）
  fail_eff >= 3 / CORRUPT / READERR / RESET 失败 → refuse=fuse（零卡写）
  IDGATE 失败 → refuse=idgate（零卡写）
→ lut3d_init / p0 / nav_store_load / settle / rec_load ...
→ fuse_arm()                          ← 紧邻 install()
    stage==ARMED 的上一飞先追加一行账本（幂等）
    提交 stage=ARMED + fail=fail_eff（双槽 + 回读）
    失败 → 不装钩；best-effort fuse_disarm() 把记录退回 stage=NONE
→ install()                           ← 这一飞第一次固件写
→ ... 第一帧 compose() 成功
→ fuse_ready()                        ← 提交 stage=READY（fail 保留，只有 RESET 清零）
→ log_entry()
```

- `fuse_arm()` 在 `install()` **之前**；`fuse_ready()` 在**第一帧 compose 之后**。
- 闸门拒绝（SAFE/IDGATE/fail 限制/CORRUPT）**零卡写、零固件写**；唯一例外是
  CORRUPT 的自动重置和 RESET 文件的复位（这两个是明确要写卡的修复动作）。
- `fuse_disarm()` 只在 ARM 提交失败后调用：把记录退回 `stage=NONE`，避免下一飞把
  "根本没装过的这一飞"记成崩溃；disarm 也失败时保留原来的 stage（日志说卡上真实的状态）。

### 3.2 失败如何累计（唯一公式）

```
fail_eff = max( record.fail + (stage == ARMED ? 1 : 0),
                账本中最后一个 0xFFFF 行之后的 0x0001 行数 )
```

- `record.fail` 是上一次提交时持久化的计数（`fuse_arm()`/`fuse_ready()` 都会写）。
- `stage == ARMED` 表示"上一飞装了钩、没到 READY"；这一次开机给它补 1。
- 账本项是独立下限：`record.fail` 被改小/丢掉时，账本仍能证明 3 次失败。
- **同一份 ARMED 记录只补一次**：如果账本里已经有 `seq == record.seq` 的 0x0001 行，
  就不再重复补；`fuse_arm()` 也只在该行不存在时追加。
- **只有 `GX9FUSE.RESET` 清零**。一次成功（READY）只写 `stage=READY`，**不清零**。
  这是设计 C 的"显式复位"语义：3 次未清除的失败是这张卡的预算，间歇崩溃也会累计
  （红队 A12 批评的"成功一次就清零"被有意去掉）。副作用：长期使用中 3 次偶发崩溃后
  需要复位；README §9 明确写出。

### 3.3 READY 的判据

- 只有 `cfg.draw && compose()` 成功执行后才提交 READY。`install()` 返回 0 不算成功。
- READY 写失败**不拒绝**当前飞行（屏幕已经是我们的）；卡上留下有效的 ARMED 记录，
  下一飞补 1 次失败。因为双槽不会毁掉旧槽，这个"补 1"是可证明的、且不会导致永久拒绝。
- `READY` 之后崩溃**不计数**（成功判据仍是"第一帧"；A13 未修，见 §9）。
- `ARMED` 之前/`READY` 之后的窗口仍不计数（A9/A13），见 §8。

### 3.4 `DRAW=0`（合法配置，不再自锁）

- `cfg.fuse && cfg.hook && !cfg.draw`：`gate_eval()` 直接跳过熔断：
  **不 probe、不读取、不 arm、不写 READY**；日志 `fuse=skipped why=nodraw`，
  `boot=/fail=/stage=` 都打印 0。
- 理由：`DRAW=0` 永远没有"画帧成功"这个可观测的 READY 信号；用没有信号的东西做熔断，
  三个正常开关机就自锁（红队 #4）。
- `SAFE` 和 `IDGATE` 仍然生效（它们是装钩前的显式安全门，不依赖画帧）。
- `DRAW=0` 即使卡上已有 `fail=3` 也照常装钩；这是有意的：这一飞不画帧，熔断不该参与。

### 3.5 `FUSE=0` / `SAFE=1` / `IDGATE=1`

- `FUSE=0`：`fuse_probe/fuse_arm/fuse_ready` 都不调用；**连 `GX9BOOT.RUN`/`GX9FAIL.LOG`
  的 open 都没有**（测试 `F8` 用 IO 计数器证明 zero open/read/write）。这是设计上的手动
  逃生门（红队 #10），保留。
- `SAFE=1`：`A:\GX9SAFE.TXT` 只要 open 成功就 `refuse=safefile why=0x32`；**优先于 FUSE**；
  navv16 的 SAFE 拒绝**不写任何熔断文件**（navv15 会写 stage=4）。计数仍保留在
  记录/账本里（SAFE 的 probe 只读；ARM 的补记发生在 arm，SAFE 到不了那一步），
  所以删掉 SAFE 后熔断仍然记得之前的失败。
- `IDGATE=1`：与 navv15 相同；身份拒绝不写熔断文件、不写 stage、也不会永久拒绝。
  navv16 把"上一飞 ARMED 的补记"推迟到 `fuse_arm()`，所以 IDGATE 拒绝是真正的零卡写。

---

## 4. 复位流程（用户操作，不需要电脑）

```
1. 关机、拔卡。
2. 在电脑上（或任何能写卡的东西）往卡根放一个文件，名字必须是：
       GX9FUSE.RESET
   内容随便，空文件也行。
3. 插卡、开机。
4. 正常情况：菜单出现；卡上的 GX9FUSE.RESET 变成 GX9FUSE.RESET.DONE；
   GX9BOOT.RUN 两个槽都是 fail=0/stage=2；GX9FAIL.LOG 末尾多一行 code=0xFFFF。
```

- 拒绝日志里一定有：`refuse=fuse reset=put GX9FUSE.RESET on card`。
- 卡上的 `怎么用.txt` 也写了这条。
- 如果复位文件放进去后仍然 `refuse=fuse why=0x3b`：说明这次复位没写成（只读卡/满盘/
  文件名不是 8.3）。换一张可写的卡，或把 RESET 文件重放一次。**它不会把卡弄得更坏**：
  写失败只表示这一轮不装，RESET 会留着下次重试。
- 恢复的另一条路：删 `GX9BOOT.RUN`（以及 `GX9FAIL.LOG`）——与 navv15 相同，但 navv16
  不再需要它。

---

## 5. 失败矩阵

“本轮装钩”指这一飞是否 `install()`；“卡写”指这一飞对熔断文件是否有写操作；
“永久拒绝”指后续开机是否必须人工删除/复位才能恢复。

| 场景 | 本轮装钩 | 本轮卡写 | 下一飞 | 永久拒绝 | 日志 |
|---|---|---|---|---|---|
| 全新卡 | 是 | ARM+READY 两次提交 | 正常 | 否 | `fuse=1 boot=1 fail=0 stage=2` |
| 上一飞 ARMED、没到 READY | 是（若 fail<3） | 追加 1 行账本 + ARM | 正常 | 否 | `fail` +1，`flog` +1 |
| 连续 3 次 ARMED 未 READY | 第 4 飞起**否** | **0** | 仍拒绝 | 是（直到 RESET/删文件） | `refuse=fuse why=0x31 fail=3` + 复位行 |
| 两槽都无效（0 B/半截/坏 CRC） | 否 | 双槽重置 + 账本 0xFFFF | **正常装** | **否** | `refuse=fuse why=0x37 fcorrupt=1` + 复位行 |
| 只有一个槽坏 | 是 | 下一次提交修复坏槽 | 正常 | 否 | 读有效槽，`fslot=` 指向它 |
| `GX9FUSE.RESET` | 是 | 双槽重置 + 0xFFFF + 改名 | 正常 | 否 | `fail=0 stage=2`，无 refuse |
| `GX9FUSE.RESET` 写失败 | 否 | 失败前可能未写 | 重试 | **否** | `refuse=fuse why=0x3b` + 复位行 |
| `DRAW=0` | 是 | **0** | 正常 | 否 | `fuse=skipped why=nodraw` |
| `FUSE=0` | 是 | **0（连读都没有）** | 正常 | 否 | `fuse=0 boot=0 fail=0 stage=0` |
| 记录 open 失败（写保护） | 否 | **0**（旧 128 B 不动） | 正常 | 否 | `refuse=fuse why=0x3a` |
| 记录写被丢弃（open 成功、write 没落） | 否 | 文件被截断（FS 语义） | CORRUPT 一次 → 再下一飞正常 | **否** | `why=0x3a`，下一飞 `0x37` |
| `fs_close` 失败 | 否 | 记录被 best-effort 退回 stage=0 | 正常 | 否 | `why=0x3a`，`fail` 不涨 |
| 账本写不进 | 否 | 记录 disarm（stage=0） | 正常 | 否 | `why=0x39` |
| 账本读错误 | 否 | **0** | 正常（错误消失后） | 否 | `why=0x38` |
| 记录读错误 | 否 | **0** | 正常（错误消失后） | 否 | `why=0x38` |
| 旧 navv15 64 B 记录（有效） | 是 | 第一次提交迁移成 128 B | 正常 | 否 | 沿用旧 `fail` |
| 旧 navv15 64 B `fail=3` | 否 | **0** | 仍拒绝 | 是（直到 RESET） | `refuse=fuse why=0x31` |
| `GX9SAFE.TXT` | 否 | **0** | 正常 | 否 | `refuse=safefile why=0x32` |
| IDGATE 拒绝 | 否 | **0** | 正常（换对机型后） | 否 | `refuse=idgate why=0x33..0x36` |

---

## 6. 日志字段

navv15 已有：`fuse= boot= fail= stage= refuse=`。navv16 新增/变化：

| 字段 | 含义 |
|---|---|
| `fuse=1` | 熔断参与本飞 |
| `fuse=0` | `FUSE=0`；不读不写任何熔断文件 |
| `fuse=skipped` | `DRAW=0`；本飞不参与熔断（配 `why=nodraw`） |
| `boot=` | 本飞编号（从记录读出后 +1；仅在有写入时持久化） |
| `fail=` | 有效失败数 `fail_eff`（§3.2 的公式） |
| `stage=` | 记录的 stage：0/1/2（3/4 只可能来自旧 navv15 记录） |
| `fslot=` | 当前有效槽 0/1（255 = 没有有效槽） |
| `flog=` | 账本里 0x0001 行的总数（跨 epoch 的历史行；判据用"上次 RESET 后"的行数） |
| `fcorrupt=1` | 本飞看到两槽都无效，已重置 |
| `refuse=` | `-` / `fuse` / `safefile` / `idgate` |
| `why=` | 数字原因码：`0x31` fail 限制、`0x32` SAFE、`0x33..0x36` IDGATE、`0x37` CORRUPT、`0x38` 读错误、`0x39` 账本写失败、`0x3a` ARM 写失败、`0x3b` RESET 失败 |
| `why=nodraw` | 仅在 `fuse=skipped` 且没有其它拒绝时出现（最后一个 `why=` 是它） |

拒绝日志的额外一行（字面量）：

```
refuse=fuse reset=put GX9FUSE.RESET on card
```

---

## 7. 测试与验证（全部离线，unicorn + 真实密封 BIN）

`test_navv16_fuse.py`：**577 条断言**，10 个 section，覆盖任务书要求的 10 项验证：

| 任务书验证项 | 套件 section | 结果 |
|---|---|---|
| 1 双槽撕裂（只写第一个槽前 N 字节）→ 另一槽可读，不报 CORRUPT | F0（N=0/1/8/16/32/48/63 双方向）+ F4 一张坏槽一张好槽 | PASS |
| 2 连续 3 次 ARMED 未 READY → 第 4 次 refuse 且零桩写 | F2 | PASS |
| 3 写失败不再永久锁死；上一份记录/下一轮正常 | F3（open 失败/写丢弃/close 失败/账本失败/整卡只读） | PASS |
| 4 两槽 0 字节 → CORRUPT → 不装但重置，下一轮正常；不写永久拒绝 | F4（7 种损坏形态） | PASS |
| 5 `GX9FUSE.RESET` → 清零、改名、正常安装 | F5 | PASS |
| 6 `DRAW=0` → `fuse=skipped`，连开 5 次不自锁 | F6 | PASS |
| 7 拒绝日志含 `reset=put GX9FUSE.RESET on card` | F7 | PASS |
| 8 `FUSE=0` → 完全不碰熔断文件（连读都没有） | F8（IO 计数器） | PASS |
| 9 三开关全 0 → 与 navv14 逐字节等价 | `test_navv16_equiv.py` **93 条** | PASS |
| 10 追加日志写满/只读 → 不计数不装钩 | F9（满 4096 B 压缩、读错误、坏 CRC、撕裂尾、epoch、幂等） | PASS |

另外：

- `test_navv16_fuse.py` 的 F10 覆盖 navv14/navv15 的七种退出路径（fuse / safefile / idgate /
  帧预算 / BACK / 坏 record / 像素守卫），并验证每种路径的卡状态。
- `check_navv16.py`：**246 条**静态断言（镜像字符串/符号/布局/顺序/`close` 返回值/why 码）。
- 继承套件：`test_lut3d_pack.py`（91 条）、`test_lut3d_hook.py`、navv12/navv11 release guards。
- 所有“零写”不是看日志：`FuseMachine` 在整个固件窗口装 store audit；拒绝时断言
  payload 自身窗口外**零 store**，并单独断言熔断文件 write 计数为 0。

运行：

```sh
sh port/gx9/navv16/build_navv16.sh
# 或单独：
python -B port/gx9/navv16/test_navv16_fuse.py  --bin port/gx9/navv16/out/navv16.sealed.bin
python -B port/gx9/navv16/test_navv16_equiv.py --bin port/gx9/navv16/out/navv16.sealed.bin \
                                               --navv14 out/GX9LDR_NAVV14.BIN
```

---

## 8. 对红队 8 条攻击的处置

> 红队 ★ 八条见 `reports/redteam-fuse-2026-12-09.md` §2。结论口径：
> **拦住** = 攻击目标未达成；**降级** = 攻击仍可能成功但代价/影响被限制并有自动恢复；
> **接受** = 设计上承认、写进文档、不假装防住。

### #1 手改字节 / 重算 CRC

**降级（接受为固有边界）。** CRC 仍只防意外，不防能写卡的人：改 `fail`/`stage` 并重算
CRC/seal 仍可绕过。navv16 增加了账本独立下限（`max(record.fail, 账本行数)`），所以
**只改记录不改账本**不再能清零一次已被记账的失败；但两处一起改仍可绕过。
`GX9FUSE.RESET` 的存在让"合法恢复"不再需要改字节。没有密钥、没有可信时钟，
无法做到防篡改；README 不把它宣传成防篡改。

### #2 快照重放（保存旧 64/128 B 再写回）

**接受（固有局限）。** 没有密钥、没有跨开机的单调外部计数器，`seq` 只是数据，不防回滚。
重放一份旧的 `fail=0/READY` 双槽仍会放行。与 #1 同类：能写卡的人可以恢复。
缓解：账本是独立的第二个文件，只回放记录而不回放账本时，`max()` 仍会看到账本里的 3 行；
但两处都回放就绕过了。文档明确"熔断不是防篡改，是防意外/防崩溃循环"。

### #3 并发/撕裂写（写一半掉电）

**拦住（读侧）+ 降级（物理窗口）。** 双槽 + 只写不活跃槽 + 每槽 `+0x3c` 最后写入的封口：
写坏一个槽，另一个仍可读；半截槽不会冒充完整记录（F0 的 7 种撕裂长度）。
剩余窗口：本 FS 的 `fs_open(mode=1)` 截断整个文件，若掉电发生在 128 B 写的前 64 B，
两槽都可能丢 → CORRUPT。navv16 把它的后果降为**一次安全空飞 + 自动重置**（F4），
而不是 navv15 的 `fail=3` 永久拒绝。见 §2.3。

### #4 `DRAW=0` 自锁

**拦住。** `DRAW=0` 直接跳过熔断（`fuse=skipped why=nodraw`），不读不写不 ARM 不 READY；
F6 连开 5 次，`fail=0 stage=0`，没有创建任何熔断文件。即使卡上预置 `fail=3` 也照常装钩，
且熔断文件逐字节不变（因为根本不打开）。

### #5 IDGATE 交互

**拦住（比 navv15 更强）。** 身份拒绝：`refuse=idgate`，不写 stage、不写熔断文件、
`fuse_arm` 不会到达；一次身份不符不会永久拒绝。navv16 还把"上一飞 ARMED 的补记"
从 probe 推迟到 `fuse_arm()`，所以 IDGATE 拒绝是**真正的零卡写**（F10.3 断言
`GX9BOOT.RUN`/`GX9FAIL.LOG` 都不存在）。日志的 `stage=` 现在是记录的真实 stage
（probe 只读，不再有 navv15 的"日志 stage 是旧值/fail 是内存值"歧义：`fail=` 明确是
本次判定用的有效值，`flog=` 单独给账本行数）。

### #6 SAFE 优先级

**拦住，且不再"先写 ARMED 白记一次"。** `SAFE` 在 FUSE 判定之前检查；`refuse=safefile
why=0x32`；`fuse_arm` 调用 0 次；SAFE 拒绝**零卡写**（navv15 会写 stage=4）。
计数保留：probe 只读，上一飞 ARMED 的 charge 仍在记录/账本里；删掉 SAFE 后下一次开机
`fail_eff` 仍然算得出来。副作用与 navv15 相同：用 SAFE 躲过一次后，删 SAFE 会立刻
看到之前的计数（这是"保留证据"的代价，不是 bug）。

### #7 多卡 A/B 交替

**接受（固有）。** 状态在卡上，所以 N 张卡 = 3N 次崩溃预算；全新卡从 0 开始。
navv16 没有引入相机内部 NVRAM 计数（写 EEPROM 风险更高，且会改相机状态）。
文档量化：**3 × 卡数**，不是"永远不触发"。

### #8 ARMED 写无可证明的 fsync

**未证（但已把能做的都做了）。** 具体改进：
1. `p_file_write()` 现在检查 `fs_close()` 返回值：close 失败 = 写失败（`-4`），
   不再"调用者以为成功"（A8 的根因）。
2. 每次提交回读**全部 128 B** 并逐字节比较，不是只信 `fs_write` 的返回值。
3. 双槽：ARMED 写入不活跃槽，旧的 READY 槽还在；即使 ARMED 写丢了，下一次读到的
   仍是旧的 READY（后果是漏记一次，而不是毁掉记录）。
4. 没有的东西不假装：`gx9.h` 没有 `fs_sync`，`fs_close` 是否真的把数据刷到 SD 介质
   **仍未证**；真机掉电矩阵（ARMED/READY/复位三个点各断电 100 次）没有跑过。
   在这一条被真机证明之前，README/报告都把熔断的耐久性标为"未证"。

**一句话**：navv15 的 A8 是"静默失效 + 无可证明的落盘"；navv16 把它降级为
"可检测的写失败 + 双槽保留旧状态 + 未证的掉电窗口"。

---

## 9. 未证 / 已知局限（不许当已证）

1. **真机没跑过**：所有结论来自 `unicorn` + 真实固件字节 + 真密封 BIN；navv16 没有上过相机。
2. **A8 掉电耐久性未证**：`fs_close` 在真机 FAT 上是否等价 fsync、SD 卡自身缓存是否吞 flush，
   都没有硬件数据；`gx9.h` 无 `fs_sync`。双槽降级了"写坏一个槽"，但"整文件 truncate →
   掉电 → 两槽全失"的物理窗口仍在（§2.3）。
3. **`fs_open(mode=1)` 的截断时机**按项目铁律 8（真机实测）建模；如果真机是延迟截断，
   A3b/A3c 的具体形态会变，但"唯一副本没有原子替换"这个根因不变。
4. **A9/A13 窗口外不计数**：`[payload_verify, fuse_arm)` 和 `[fuse_ready, 结束)` 的崩溃仍
   一次都不计。navv16 没有把 ARMED 提前（那会引入"每次开机多写一次"和"干净拒绝要 disarm"
   的新复杂度，超出本次任务书范围）。这是**有意保留**的边界，不是漏修。
5. **A12 间歇崩溃**：navv16 改成"成功不清零、只有 RESET 清零"，所以间歇崩溃**会**累计；
   代价是长期使用中 3 次偶发崩溃后需要一次显式复位。这是设计 C 的直接结果。
6. **跨卡 3N**：#7，固有。
7. **人类可写卡就能绕过**：#1/#2，CRC 无密钥。
8. **`FUSE=0` 是逃生门**：一行 CFG 就能关掉熔断（#10）。这是设计选择；README 明说。

---

## 10. 交付物 / 构建 / 文件地图

```
port/gx9/navv16/
  fuse.c / fuse.h          双槽记录 + 失败账本 + RESET（本版本的全部新逻辑）
  plat_gx9.c               p_file_read/p_file_write 的错误码与 close 判定
  navanav.c                闸门顺序、DRAW=0、日志字段、复位指示行
  navv16_harness.py        unicorn 机器（独立实现卡上格式 + 故障注入 + store audit）
  test_navv16_fuse.py      577 条断言（F0..F10）
  test_navv16_equiv.py     93 条断言（navv16 vs navv14）
  check_navv16.py          248 条静态断言
  build_navv16.sh          一条命令：编译/链接/密封/检查/测试/发布/制卡
  mk_cards_navv16.py       三张桌面卡
  README.md                本文件
out/GX9LDR_NAVV16.BIN      发布物（GXLD + 40 B GX9S trailer）
out/NOVALANG_NAVV16.BIN    语言包（= navv15 的，75008 B）
reports/navv16-2026-12-09.md  交付报告（含红队 8 条与断言明细）
```

构建：

```sh
cd D:\deepseek-harness\default-workspace\nova-gx9
sh port/gx9/navv16/build_navv16.sh
```

构建会在开始和结束各校验一次：navv2..navv15、novahold、novanav、hookdraw、repo 的
manifest 不变，9 个已发布 BIN + navv11..navv15 的 sha256 不变。任一处变化 → 拒绝完成。

桌面卡（`~/Desktop/`）：

| 卡 | 内容 | 用途 |
|---|---|---|
| `GX9卡-navv16-全功能` | 全开关 + FUSE/SAFE/IDGATE | 日常使用 |
| `GX9卡-navv16-零写` | 只装显示钩子，不写任何相机设置 | 只读/演示 |
| `GX9卡-navv16-熔断测试` | 与全功能相同 + 预置双槽 `fail=3` + 3 行 `GX9FAIL.LOG` | 验证拒绝：零装零写，日志 0x31，含复位指示 |

每张卡在生成时都会用自己的 CFG 在 unicorn 里真飞一次；熔断测试卡额外断言
`GX9BOOT.RUN`/`GX9FAIL.LOG` 逐字节不变。

---

## 11. 从 navv15 迁移

- 旧卡上的 64 B `A:\GX9BOOT.RUN`（ver 1）会被读取：`fail=3` 的卡仍然拒绝（不会因为升级
  被悄悄放行）；第一次 ARM/READY 提交时自动写成 128 B 双槽。
- 旧卡的 64 B 文件如果已经损坏（0 B/半截），navv16 按 CORRUPT 处理：一次安全空飞 +
  自动重置，不再永久拒绝。
- 旧卡没有 `GX9FAIL.LOG`：账本不存在 = 0 行，`record.fail` 是唯一来源；下一次失败会
  新建账本。
- 从 navv16 回退 navv15：navv15 只认 64 B，会把 128 B 文件当 CORRUPT → `fail=3` 永久拒绝。
  **回退前删掉 `GX9BOOT.RUN` 和 `GX9FAIL.LOG`**；或先放 `GX9FUSE.RESET` 让 navv16 复位
  （仍是 128 B，navv15 依然读不了）。这条写进卡上的 `怎么用.txt`。

---

## 12. 设计取舍（为什么不是别的做法）

- **为什么不用"临时文件 + rename"**：`gx9.h` 没有 `fs_rename`；`fs_remove` 有，但没有原子替换。
- **为什么不用两份文件（A/B 两个文件）**：任务书明确要求"文件固定 128 B = 两个 64 B 槽"；
  而且两文件同样逃不过 `fs_open(mode=1)` 的截断语义（每个文件仍是非原子写）。
- **为什么账本是"读-改-写"而不是真 append**：FS 没有 append 模式；逻辑上只追加、已有行不改，
  回读证明后才算数。
- **为什么 CORRUPT 重置而不是 fail=3**：任务书 A 的明确要求；理由是一次掉电和三次真崩溃
  不该等价，惩罚用户不合理。
- **为什么失败不清零（只有 RESET 清）**：任务书 B/C 的"未清除"语义；代价是间歇崩溃会累计，
  已在 §9 写明。
- **为什么 DRAW=0 完全跳过而不是"写 READY"**：任务书 D 的明确要求；没有画帧就没有
  "READY 可观测"这个前提。
