# navv20 — LUT 钩子按调用者 LR 分流（回放 / 固定图像路径不套 LUT）

> 2026-12-11 · 交付目录 `port/gx9/navv20/` · 发布物 `out/GX9LDR_NAVV20.BIN`
> 父版本 navv19（`out/GX9LDR_NAVV19.BIN`，sha256 `c737e1bd…c57273`，只读输入）
> 依据：对方 2026-12-11 真机验证的发现（`0x0403F322` = dispatcher / `0x0403E07A` = 固定图像）
> 我们的复核：`reports/navv20-2026-12-11.md` §1（真固件字节，地址成立）

---

## 0. 一句话结论

navv20 只改 LUT 一处：**apply 的两条入口分支都装上，relay 按 `lr & ~1` 分流**。

- `lr & ~1 == 0x0403E07A`（回放 / 自动回看预览的“备用固定图像”路径）：
  把该 image 的 section **恢复原厂** `flags=0 / value=0 / mode=0`，`dcache_clean(sec, 0xC20)`，
  **绝不写 `sec+0x000`**（固件已在那里放 unit 0/1），节点区、签名、unit 一个字节不动，然后照常调 apply。
- 其它（dispatcher 路径 `0x0403F322`）：照 navv19 写 `flags=0x07 / value=0 / mode=7 / 729 节点 / 签名`。

relay 重写成 **`lut_relay.S`（手写 Thumb-2，零栈帧、零局部变量、无 `bl`/`blx`）**：
不 push/pop、不 sub sp、不碰 r4-r11、不改 LR，dcache 清理是内联的 DCCMVAC 循环，最后 `bx` 尾跳到
apply，apply 自己的 `pop {r4,pc}` 返回到被替换分支原本该回的地方。

---

## 1. 两条 apply 路径（以我们镜像 `out/gx9_dec/03_program.bin` 为准）

全 program 段里 `0x0403E990` 只有两个**直接**调用者（且 `0x0403E990` 作为字面量出现 0 次）：

| # | 调用点 | 指令 | apply 入口的 LR | 用途 |
|---|---|---|---|---|
| A | `0x0403F31E` | `bl 0x0403E990` | **`0x0403F322`** | dispatcher：取景 / 拍照（avio+0x138 ≠ 0xFF） |
| B | `0x0403F7B6` | `b.w 0x0403E990` | **`0x0403E07A`** | 备用固定图像：回放 / 自动回看预览（avio+0x138 == 0xFF） |

路径 B 的调用链（实测反汇编）：

```
0x0403E06C  cmp r5,#0x22
0x0403E070  movs r0,#1
0x0403E072  b   0x0403E076
0x0403E074  movs r0,#0
0x0403E076  bl  0x0403F71E        ; 返回地址 = 0x0403E07A
...
0x0403F71E  push {r4,r5,r6,lr}
0x0403F726  mov  r0,r4
0x0403F728  bl  0x0403F5BC        ; 每次把 +0x14E8/+0x14EA/+0x14EC 清 0（= section+4/+6/+8）
...
0x0403F7AC  movw r0,#0x14E4
0x0403F7B0  add  r0,r4
0x0403F7B2  pop.w {r4,r5,r6,lr}   ; LR 恢复成 0x0403E07A（调用 0x0403F71E 的返回地址）
0x0403F7B6  b.w 0x0403E990        ; 尾跳，所以 apply 看到的 LR 就是 0x0403E07A
```

**与对方说法的差异（重要）**：对方说“apply 有两条调用路径，返回地址 0x0403F322 / 0x0403E07A”，
这在我们的镜像里**成立**，但前提是你要在 **apply 入口** 或 **0x0403F7B6 这条尾跳分支** 上观察。
navv13/navv19 只钩了 A（`0x0403F31E` 的 BL），A 的 BL 永远把 LR 设成 `0x0403F322`，
所以**旧钩子不可能看到 0x0403E07A**。navv20 因此新增站点 B；只改旧 relay 的 LR 条件是无效的。

---

## 2. 实现（相对 navv19 改了哪些文件）

| 文件 | 变化 |
|---|---|
| `lut_hook.h` | 新增 `LUT_SITE2 0x0403F7B6` / `LUT_SITE2_ORIG 0xB8EBF7FF` / `LUT_ALT_RET 0x0403E07A` / `LUT_FIXED_SEC_LEN 0xC20` / `LUT_WHY_SITE2 0x6B`；新增 `lut3d_relay_config/…_apfix/…_lr_count/…_lr_at/…_site2_word` 原型 |
| `lut_hook.c` | 两站点 install / release（各自邻居检查、收养、回读、失败回滚）；`enc_bw()`（B.W 而不是 BL——BL 会毁掉 LR）；`dec_branch()` 同时认 BL/B.W；`lut3d_relay_config(engine, lr_probe)`；计数器 `g_lut3d_frames/writes/apfix`；`g_lut3d_lr_ring[10]`；**C 版 relay 删除** |
| `lut_relay.S` | **新增**。真正跑在 apply 前的 relay：LR 分流、签名/节点/字段写入、固定图像恢复 + 内联 DCCMVAC、尾跳 apply。零栈、无局部变量、无 `bl` |
| `navanav.c` | LUT 安装条件 `if (cfg.luthook || cfg.lutprobe)`，先 `lut3d_relay_config(cfg.luthook, cfg.lutprobe)`；日志新增 `apbl= apfix= lutobs=`，LUTPROBE 时加 `lutlrn= / lutlr=` |
| 其余 `.c/.h/.S` | navv19 的逐字节拷贝（`lut3d_lite.c/.h`、菜单 write 路径、白名单、REAL=0 等都没动） |

安装/释放语义：

- 两站点各自要求 **原厂字** 或 **本次飞行自己的分支字**（收养）；野值 fail-closed，一个字节不写。
- 站点 A 邻居：`0x0403F318`(movw r0,#0x14E4) / `0x0403F31C`(add r0,r4) / `0x0403F322`(mov r0,fp)。
- 站点 B 邻居：`0x0403F7B2`(pop.w {r4,r5,r6,lr}) / `0x0403F7BA`(ldr r4,[pc,#0x7c]，还是个跳转目标)。
- 释放时各自读回校验；trampoline（`0x03E9F0EC` 的 8 字节）**永不擦除**（P0 规则）。
- 装了 A 没装 B（或反之）时，release 只恢复“仍是我们的”那一个，返回 `0x72 NOTOURS`。

---

## 3. 栈约束（硬要求）

`lut_relay.S` 的静态契约（`check_navv20.py` C10 + `test_navv20_lutlr.py` F 组从**链接后的字节**复核）：

```
无 push / 无 pop / 无 sub sp / 无 add sp / 无 [sp] 访问
无局部变量（汇编函数，0 字节栈帧）
无 bl / blx（dcache 清理是内联的 DCCMVAC 循环；最后只有 bx r3 尾跳 apply）
不写 r4-r11（AAPCS 保持；r0=section 原样传给 apply）
不写 LR（apply 的 pop {r4,pc} 回到被替换分支的原返回地址）
```

为什么用 B.W 钩站点 B：如果在那里写 BL，BL 会把 LR 改成“我们 relay 后面的地址”，
`0x0403E07A` 就永远消失了；B.W 是纯跳转，LR 不动。trampoline 的 `ldr.w pc,[pc,#0]` 也不动 LR。

---

## 4. `apbl=` / `apfix=` / `LUTPROBE` 的语义

日志（只在 `LUTPROBE=1` 或 `LUTHOOK=1` 时出现）：

```
lutprobe= luthook= lutst=（安装时 1=装上；释放后回到 0；0x6x=失败码） luton= lutsel= lutcard= lutw=
lutf=        relay 进入次数（两条路径都算）
lutr= apbl=  dispatcher 路径写入次数（同一计数的两个名字；apbl= 是对外名字）
apfix=       固定图像路径被恢复原厂的次数
lutobs=      1 = relay 只观察（LUTHOOK=0 + LUTPROBE=1）
lutrel= lutflags= lutmode=
（LUTPROBE=1 时）lutlrn= 去重后的 LR 个数（≤8）
                 lutlr=  前 8 个不同 LR，逗号分隔，如 0x0403F322,0x0403E07A
                 lutk0i0/lutk0i1/lutk1i0/lutk1i1= 四个已知 section 的只读快照
```

**`LUTPROBE=1` 的语义扩展（必须知道）**：navv13..navv19 的 `LUTPROBE=1` 只读、不装钩子；
navv20 为了让 `LUTHOOK=0 LUTPROBE=1` 的探针卡也能看到 LR，**LUTPROBE=1 会装同一个钩子，
但 relay 在两条路径上都一个 section 字节都不写**（`lutobs=1`、`apbl=0`、`apfix=0`）。
它仍会改 2×4 字节固件指令 + 8 字节跳板（都在 RAM 里），不写 LUT section、不写相机设置。
要“绝对零代码改写”，把卡片的 `LUTPROBE` 设为 0。

等价性边界（交付验证项）：**`LUTHOOK=0 LUTPROBE=0` 与 navv19 逐字节等价**
（`test_navv20_equiv.py` 79 checks：帧、日志、固件 patch 字、store audit、卡文件）。
`LUTPROBE=1` 是 navv20 有意的观察扩展，不与 navv19 等价——已在探针卡说明里写明。

---

## 5. 产物与卡

| 产物 | 说明 |
|---|---|
| `out/GX9LDR_NAVV20.BIN` | 封尾版（raw 244,836 B + 40 B GX9S），entry `0x00A13008`，sha256 `5687dcdc…083d` |
| `out/NOVALANG_NAVV20.BIN` | navv19 语言包逐字节副本（75,008 B，`7a5365dd…fc1f`） |
| `port/gx9/navv20/out/` | 中间件、disasm/nm/size、build-info |
| 桌面 `GX9卡-navv20-LUT` | `REAL=0 LUTHOOK=1 LUTPROBE=0` + OSDOFF=1/MUTEKEY=0/UIQ=0/SAFE=1/IDGATE=1/FUSE=0 |
| 桌面 `GX9卡-navv20-LUT探针` | `REAL=0 LUTHOOK=0 LUTPROBE=1` + 同上 |

两张卡都带全 6 个键位（`KEY_UP=0x08 KEY_PREV=0x40 KEY_DOWN=0x10 KEY_NEXT=0x20 KEY_SET=0x1000
KEY_BACK=0x480`），并过 `port/gx9/check_card_cfg.py`（exit 0）。

---

## 6. 复算

```sh
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/navv20/build_navv20.sh

# 单独跑（推荐的阅读顺序）：
python port/gx9/navv20/test_navv20_lutlr.py        # 157: 两条真实入口字节 + relay/零栈
python port/gx9/navv20/test_navv20_probe.py        #  73: 真 payload 的探针卡/引擎卡/惰性卡 + 日志
python port/gx9/navv20/test_navv20_equiv.py \
  --bin port/gx9/navv20/out/navv20.sealed.bin --parent out/GX9LDR_NAVV19.BIN   #  79
python port/gx9/navv20/check_navv20.py --elf port/gx9/navv20/out/navv20.elf \
  --bin port/gx9/navv20/out/navv20.bin --sealed port/gx9/navv20/out/navv20.sealed.bin \
  --nm port/gx9/navv20/out/navanav.nm.txt          # 179 (navv19 的 128 + navv20 的 51)
# navv19 的 921 条断言（原文件不改，跑在 navv20 BIN 上）由 build_navv20.sh 自动执行
```

---

## 7. 未证 / 边界（明说）

- **真机未跑**：两条路径的 LR 来自真固件反汇编；`LR=0x0403E07A → section 恢复原厂 → apply 看到
  mode=0` 是 unicorn + 真固件字节的离线证据（`test_navv20_lutlr.py` C 组、`test_navv20_probe.py`
  P/E 组）。“回放里不再染色”最终要以真机回放画面 + 日志 `apfix=`/`lutlr=` 为准。
- **路径 B 的 section 在固件里本来就会被 `0x0403F5BC` 每帧清一次**（`0x0403F70E..0x0403F71C`）。
  我们的恢复在正确性上是“防御性重复”：保证即使有别的写（菜单、上一次我们的写、共享 section）
  残留 mode=7，apply 入口看到的仍是 0/0/0。真机上如果 `apfix=` 正常增长而画面仍有染色，说明
  染色不在 apply 这一层，要另查（这条写进报告）。
- **`LUTPROBE=1` 会装观察钩子**（见 §4），这是相对 navv19 的语义变化；探针卡说明与报告都写了。
  如果要求探针卡绝对不改写代码，把 LUTPROBE 改 0（日志就没有 lutlr=）。
- **只认本镜像自己的分支字**：镜像大小/布局变化会改变 B.W/BL 编码；旧卡留下的字若不再匹配，
  install 会 fail-closed（`lutst=0x6B/0x61`），一个字节都不写。
- 计数器是普通 RMW，SMP 下极小概率丢一两个数（navv19 的计数器也一样）；只作诊断。
