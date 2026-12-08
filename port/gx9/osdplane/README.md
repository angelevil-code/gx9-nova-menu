# `port/gx9/osdplane` — 冻结期间关掉相机叠层 A/B/C（可见性 applier 钩）

> 2026-12-08 · 角色 `osd-research` · **这是模块，不是独立载荷**。集成方式由 lead 决定。
> 分析全文与证据：`reports/osd-plane-off.md`（指令地址 + 字节 + 反汇编 + 真机 RAM dump + unicorn）。

## 一句话

钩住 GX9 的可见性总闸最终写点 **`0x0407F9AA`**，在 armed 时把记录里的 **`v[4]/v[5]/v[6]`**（叠层 A/B/C 的使能模式）清零；
**从不碰 `v[7]`**——那是扫描输出我们自己那块帧（F = `0x09DB0800`）的 UI 平面。退出时停过滤并用最后一次固件记录回放恢复。

## 文件

| 文件 | 作用 |
|---|---|
| `osdplane.c` | `op_vis_filter()`（钩体，纯 C，无 libc）、`op_install/uninstall/arm/disarm`、B.W 编码器、fail-closed 阶梯、计数器 |
| `osdplane_stub.S` | 28 B 近端 trampoline：保存寄存器 → `blx op_vis_filter` → 恢复 → 重放 `push {r4,lr}; sub sp,#0x138` → `b.w 0x0407F9AE` |
| `osdplane_stub.ld` | 把 `.stubv` 钉在 **`0x03E9F0C8`**（loader 槽 padding；与 `planepin` 同一槽，**二者互斥**） |
| `README.md` | 本文件 |

## 固件事实（全部可从 `out/gx9_dec/03_program.bin` 逐字节复核）

| 常量 | 值 | 说明 |
|---|---|---|
| `OP_APPLIER` | `0x0407F9AA` | 4 字节 `10 b5 ce b0` = `push {r4,lr}; sub sp,#0x138` |
| `OP_CONT` | `0x0407F9AE` | `04 46` = `mov r4,r0`，重放后从这里继续 |
| `OP_LOCK_ACQ/REL` | `0x0406C278 / 0x0406C6D6` | 固件自旋锁 0x13（`cpsid i` + `ldrex/strex`），退出回放时用 |
| `OP_UI_MODE` | `0x05EC4144` | 每输出 u32，固件自己的 UI 平面模式缓存（1..3） |
| `OP_STUB_ADDR` | `0x03E9F0C8` | stub 必须链接在这里，否则 `op_install()` 返回 `-1` |
| `OP_STUB_LIT_OFF` | `0x18` | stub 内唯一字面量（`op_vis_filter\|1`） |

调用链：`AVIO_PLANE_SetVisibility 0x0406C47C` → `builder 0x0406C2B2` → `bl 0x0407F9AA`（唯一调用者 `0x0406C368`）→ 四个叶子。
记录 `v[0..10]`：`[0]=out, [1]=master, [2]=PIC1, [3]=PIC2, [4]=A, [5]=B, [6]=C, [7]=UI 模式, [8]=第二使能, [9]=0, [10]=2`。

## 集成契约

### 1. 平台函数（映射到载荷现有的 peek/poke/patch/cache helper）

```c
uint8_t  op_plat_peek8(uint32_t addr);
uint32_t op_plat_peek32(uint32_t addr);
void     op_plat_poke32(uint32_t addr, uint32_t val);
void     op_plat_code_patch(uint32_t addr, const uint8_t *bytes, uint32_t len); /* 写 + dcache clean + icache inv + dsb/isb */
void     op_plat_sync(void);
```

> 建议直接转发 `port/gx9/novahold` 的 `p_peek8/p_peek32/p_code_patch/dcache_clean`（名字以集成时的代码为准）。

### 2. 链接

- 模块本体：放在载荷的普通 `.text/.data/.bss`（`op_install` 不假设基址，只要求 `&op_stub` 落在 `0x03E9F0C8`）。
- stub：用 `osdplane_stub.ld` 单独链接（`--defsym=OP_CONT=0x0407F9AE`），把 28 B 切出来放进载荷镜像的 **固定 VMA `0x03E9F0C8`**。
  - 与 `port/gx9/planepin/stub_pin.S` **共用同一个 56 B 槽**（planepin 的两个 28 B stub 在 `0x03E9F0C8` 和 `0x03E9F0E4`）。**同一轮只能装一个模块**；若两个都要，需把其中一个挪到其他已验证的 padding，并同步改常量+脚本。
  - 这也意味着：装钩前必须确认 `0x03E9F0C8..0x03E9F0E4` 是全 `0xFF`（novahold 的 `install()` 已有同类自愈逻辑，可复用顺序契约）。

### 3. 使用顺序

```c
/* 载荷启动、拿到显示所有权之后 */
if (op_install() != 0) { /* 不改一个字节，记拒绝码，放弃 */ }
op_arm();                       /* 冻结开始 */

/* ... 冻结期间 ... */

/* 交还前（建议在"放行一个完整帧"之前）： */
op_disarm(1);                   /* 1 = 用最后一次固件记录回放 A/B/C；0 = 只停过滤，交给固件下一次变更 */
op_uninstall();                 /* 只还原自己的 4 字节 patch；不是自己的 patch 会拒绝 */
```

`op_disarm(1)` 会取固件锁 0x13 调一次 `0x0407F9AA`（此时入口是我们的 stub，armed=0 直通），把最后一次记录的 A/B/C 原值写回去；
若相机状态已变，只是瞬时旧值，下一次固件可见性变更会纠正。**不要**在 ISR 里调用 `op_disarm`。

### 4. fail-closed 拒绝码

| 码 | 含义 |
|---:|---|
| `-1` | `&op_stub != 0x03E9F0C8`（链接地址不对） |
| `-2` | `0x0407F9AA` 的 4 字节不是 `10 b5 ce b0` |
| `-3` | 续点 `0x0407F9AE` 不是 `04 46` |
| `-4` | stub 字面量不是 0（槽里已有别人的钩子） |
| `-5` | B.W 超 ±16 MiB（stub 不在可达范围） |
| `-6` | patch 回读不符 |

任何一条：**一个字节都不写**。运行时 `v==NULL` / 未 4 对齐 / `v[0]>1` / `v[1]==0` 一律直通，只计数。

## 离线验证（已跑）

```bash
python out/osdplane/test_applier_unicorn.py        # 13 assertions passed（真 builder + 真 applier + 4 个真叶子）
tools/llvm/bin/clang.exe --target=armv7a-none-eabi -march=armv7a -mthumb \
    -c port/gx9/osdplane/osdplane.c -o /tmp/osdplane.o   # COMPILE-OK
```

关键断言：`builder(mask=0x99)` → A `0x10001411`；**同一路加 `v[4..6]=0` 钩子 → A/B/C 全 `0x10001400`，UI 保持 `0x1A1`**；
`mask` bit3=0（`v[7]=0`）→ UI `0x1A1 → 0x0A0`（**这就是"碰 v[7] = 自己黑屏"的反证**）。

## 风险（按重要性）

1. **归属未证**：A/B/C 不一定是"对焦点网格/四箭头"所在的层。先做 `reports/osd-plane-off.md §5.2` 的 **E1 只读日志实验**（不改状态），确认按方向键时 applier 是否被调用、`v[4..6]` 是否变化，再 arm。
2. **固件自己会关 UI 平面**：屏幕转场时 `v[7]` 可能被固件置 0，导致我们也黑屏——不是本模块改的。建议日志记录 `v[7]` 与 `0x05EE5DE4+idx*0x400+0x190`；可选兜底（默认关闭）见 `osd-plane-off.md §6.3`。
3. **回放/残留**：`op_disarm(1)` 回放的是"最后一次记录"，可能与当前状态差一拍；卸载时若入口字节已被别人改过，本模块拒绝还原——需要载荷的 journal 记一笔"我们装过钩"。

## 不做什么

- 不写影子块 `0x05EE5DE4+…`（只让固件的叶子写，避免与显示 DMA 抢缓存）。
- 不碰 `v[7]`、不碰 `v[1..3]`。
- 不写 flash、不碰 `0x70` 写命令、不碰 `0x40000000`。
- 不改 `repo/`、`port/gx9/{novahold,navv2,navv3,hookdraw}`。
