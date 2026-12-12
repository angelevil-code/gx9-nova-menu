# LUT 强度 + 回放不二次上色 — 两张强度卡与离线判据（2026-12-12）

> 任务：把「LUTSTR 强度档是否线性」和「回放会不会把照片再染一次」在真机上验清楚。
> 本轮交付的是**两张可直接上机的强度卡、六步操作与判据、以及离线能证明的全部结论**。
>
> **本轮没有真机。** 标「离线已证」的都有可复算的脚本输出；标「真机待验」的只有相机能回答。
> 全文没有任何一处把本轮的产物说成真机验证过的结论。

---

## 0. 一页纸

| 问题 | 现在能说到哪 | 证据 |
|---|---|---|
| 两张强度卡做好了吗？ | **做好了**：`GX9卡-强度0` / `GX9卡-强度2` 已在桌面，各 5 个文件 | §2、`out/lut-strength-test/verify.log` A 段 |
| 两张卡与已验证卡只差 `LUTSTR` 一行？ | **是**：CFG 40 行里 39 行逐字节相同，唯一差异是 `LUTSTR=4→0/2`（脚本断言） | §2、`verify.log` A/A2 |
| `LUTSTR=0` 真的是恒等表？ | **离线已证**：装机后 section 的 1458 个 u16 逐字等于 `identity_table()`；日志 `lutstr=0 lutstrp=0` | §3、C 段 |
| `LUTSTR=2` 真的是 50%？ | **离线已证**：729 个节点的 Y 词**全部等于 32**（常数），Cb/Cr 与卡表逐字相同；日志 `lutstr=2 lutstrp=50` | §3、C 段 |
| 强度卡过卡检查了吗？ | **是**：navv28 的 `check_cfg_navv28.py` 对每张卡 **26 项 0 失败** | `cardcheck-强度0.txt` / `cardcheck-强度2.txt` |
| 回放会二次上色吗？ | **离线已证**：回放路径（LR=`0x0403E07A`）把 section 的 flags/value/mode 清回 0，节点/签名/unit 一个字节不写，`apfix++`；下一次实时取景 apply 又把 mode 7 写回 | §4、D 段 |
| 用户几步能验完？ | **6 步**（四张卡：无 LUT / 强度0 / 强度2 / 直通） | `out/lut-strength-test/怎么做.txt` |
| 判据一句话？ | **强度0 应正常、强度2 应灰蒙、回放应与 JPEG 文件一致（都反相）**；任何一条不符，按 §7 的表定位 | §5、§7 |
| 验证多少条？ | **132 条断言，0 失败**；另有 `check.py --selftest` **10/10** 与真实照片派生集 **4/4** | `verify.log`、`selftest.log`、`selftest-realphoto.log` |

---

## 1. 交付物

### 1.1 桌面卡

| 卡 | 文件 | 大小 | sha256（前缀） |
|---|---|---:|---|
| `GX9卡-强度0` | GX9LDR.BIN | 268 616 | `3d3e56aa…3f67` |
| | NOVAHOLD.CFG | 509 | `16c6f704…11f2` |
| | NOVALUT.BIN | 2 948 | `6cbcb8ad…9408` |
| | NOVALANG.BIN | 75 008 | `7a5365dd…fc1f` |
| | 怎么做.txt | 3 181 | — |
| `GX9卡-强度2` | GX9LDR.BIN | 268 616 | `3d3e56aa…3f67` |
| | NOVAHOLD.CFG | 509 | `6a104b3a…9ef6` |
| | NOVALUT.BIN | 2 948 | `6cbcb8ad…9408` |
| | NOVALANG.BIN | 75 008 | `7a5365dd…fc1f` |
| | 怎么做.txt | 3 198 | — |

两张卡的 BIN / LUT / LANG 与桌面上已验证的 `GX9卡-LUT直通` **逐字节相同**；CFG 是同一份
509 B 文本，只把第 27 行 `LUTSTR=4` 换成 `0` / `2`。

### 1.2 工作区

| 文件 | 作用 |
|---|---|
| `out/lut-strength-test/怎么做.txt` | **主文档**：四张卡 / 六步 / 判据 / 日志 / 边界 |
| `out/lut-strength-test/check.py` | 判 JPEG：正常 / 反相 / 半反相；含 `--selftest` |
| `out/lut-strength-test/mk_cards_lutstr.py` | 生成两张卡（可重跑；`--force` 覆盖） |
| `out/lut-strength-test/verify_lutstr.py` | 卡结构 + 恒等/半反相表 + 回放清零的离线证明（132 条） |
| `out/lut-strength-test/make_realphoto_selftest.py` | 用真实相机 JPEG 派生 check.py 的固定测试集 |
| `out/lut-strength-test/verify.log` | 132 条断言的输出（0 失败） |
| `out/lut-strength-test/cardcheck-强度0.txt` / `cardcheck-强度2.txt` | navv28 卡检查器各 26 项 |
| `out/lut-strength-test/selftest.log` | 合成图自检 10/10 |
| `out/lut-strength-test/selftest-realphoto.log` | 真实照片派生集 4/4 |
| `out/lut-strength-test/cards-manifest.json` | 两张卡的清单与 CFG sha |
| `out/lut-strength-test/selftest-imgs/` | 派生自真实相机 JPEG 的四张判据图 |
| `out/lut-strength-test/selftest-mismatch/` | 不同场景对照（判据必须拒绝瞎判） |

**只新增文件**：本轮的生成/验证脚本没有写 `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、
其他卡包；来源卡 `GX9卡-LUT直通` 只被读取（其 CFG mtime 仍是 10:08）。

---

## 2. 两张卡：只动 `LUTSTR` 一行

`mk_cards_lutstr.py` 先断言来源卡是已验字节（BIN 268 616 B / LUT 2 948 B / LANG 75 008 B，
三个 sha 全对，`kit/payload_seal.py verify` 通过），再做**行级**替换：

```diff
--- GX9卡-LUT直通/NOVAHOLD.CFG
+++ GX9卡-强度0/NOVAHOLD.CFG
@@ -27 +27 @@
-LUTSTR=4
+LUTSTR=0
```

```diff
--- GX9卡-LUT直通/NOVAHOLD.CFG
+++ GX9卡-强度2/NOVAHOLD.CFG
@@ -27 +27 @@
-LUTSTR=4
+LUTSTR=2
```

`verify_lutstr.py` 的 A 段（每张卡 28 条）与 A2 段（3 条）复算：

- CFG 都是 509 B、40 行；
- 与已验证卡逐行比较，**唯一差异**是 `("LUTSTR=4","LUTSTR=0"/"LUTSTR=2")`；
- 其余 **39 行逐字节相同**；
- `LUTHOOK=1 AWAY=1 LUTPROBE=0 REAL=0 OSDOFF=1`，六个按键掩码一个不差；
- 两张新卡彼此也只差 `LUTSTR` 这一行。

**写入次数/时机不变**：三张卡在 unicorn 里装机都是 `lutw=2`（两个 image section 各写一次），
`lutf/apbl` 仍是 0（还没跑帧）—— 强度卡只换表内容，不换“AWAY 装机写一次、之后固件每次 apply
由 relay 重写”的既有行为。真机上看到的 `lutf=1`（第一次 apply）在强度卡上沿用。

卡检查（navv28 自带检查器，**不传 profile** —— `--profile lut` 把 `LUTSTR=4` 钉死了，而本实验
就是要改这一行）：

```
check_cfg_navv28: 26 checks, 0 failed
PASS -- NOVAHOLD.CFG is a valid navv28 card
```

两张卡的完整输出：`out/lut-strength-test/cardcheck-强度0.txt`、`cardcheck-强度2.txt`。

---

## 3. `LUTSTR` 的语义：0 是恒等，2 是常数 32（不是“半对比度”）

### 3.1 源码依据

- `port/gx9/navv28/lut_cfg.h:18`：`LUTSTR=0..4  0/25/50/75/100 percent, 4 = the card table untouched`。
- `navanav.c:3199-3202`：默认 0，但**只有卡上写了这个键才应用**；`navanav.c:3541-3543`：
  卡的 `LUTSTR` 覆盖 `a:\NOVAUI.CFG`。
- `lut_str.c:28-40`：
  - rung 4 = 卡表**逐字节拷贝**（不是 100% 混合，避免浮点误差移动默认档）；
  - rung 0..3 = `lut9_strength(卡表, 混合表, rung*25)`，签名高字节 = `0x4D + rung`。
- `lut9.c:73-80`：`dst = identity + s/100 * (src - identity)`，整数四舍五入，clamp 0..63。

### 3.2 为什么 rung 2 一定是“平灰”

卡上的表是纯亮度负片：`src(Y) = 63 - Y`（Cb/Cr 不动）。混合公式对每个 Y 节点：

```
v = t*100 + (63 - t - t)*50 = 100t + 3150 - 100t = 3150
v = (3150 + 50) / 100 = 32        （对每一个 t 都一样）
```

也就是说 **729 个节点的 Y 全部变成常数 32**；三线性插值一个常数的结果还是 32。所以 rung 2
不是“对比度降低一半”，而是**亮度塌成一条平线**（6-bit 的 32/63 ≈ 50.8%）。颜色（Cb/Cr）
仍是原样，所以肉眼看是“均匀灰雾里还留着颜色”。

`verify_lutstr.py` 在真 payload 上把 section 的 1458 个 u16 读出来，与**独立重写的 Python
混合**逐字比对：

| 卡 | 读到的 Y 词 | Cb/Cr | 与独立混合 | 签名高字节 |
|---|---|---|---|---|
| 强度0 | `{0,8,16,24,32,40,48,56,63}`（恒等格点，9 个值） | 与恒等表一致 | **完全相同** | `0x4D` |
| 强度2 | `{32}`（**只有一个值**） | 与卡表逐字相同 | **完全相同** | `0x4F` |

附带断言：`g_lut3d_pack[1]` 与 section 逐字相同；`mk_invert_lut.identity_table()` 的打包结果
就是 rung 0 的表；pack/unpack 往返不丢字节；签名仍是 `…L?X3L`。

> 这条“常数 32”的结论有一个副产品：如果真机上 rung 2 看到的是“还能辨认内容、只是淡了的
> 反相”，那不是我们预期的 50/50 线性混合 —— 先留照片和日志，不要改代码（见 §7）。

---

## 4. 回放不二次上色：离线已证到哪

### 4.1 机制（navv20 的分流，navv28 原样保留）

固件的 apply `0x0403E990` 只有两个调用者（`reports/navv20-2026-12-11.md` §1）：

| 路径 | 站点 | 进入 apply 时的 LR | 我们做什么 |
|---|---|---|---|
| A 实时取景/develop | `0x0403F31E`（`bl`） | `0x0403F322` | 写 flags=0x07 / value=0 / mode=7 + 729 节点 + 签名 |
| B 固定图像/回放 | `0x0403F7B6`（`b.w`，`0x0403F71E` 先 `pop` LR） | `0x0403E07A`（Thumb 位置位时 `0x0403E07B`，relay 用 `lr & ~1` 比较） | 把 flags/value/mode **清回 0**，节点/签名/unit 一个字节不写 |

`lut_relay.S:166-203`：路径 B 先清 `[r0,#4]`（flags+value 一个 word）和 `[r0,#8]`（mode），
再 `DCCMVAC` 清 0xC20 字节 D-cache，`apfix++`，最后 `bx` 尾跳进固件 apply —— 所以 apply
看到的是“原厂、没有 LUT 可套”的 section。`lut_relay.S:186` 的注释写死了“NEVER sec+0x000”：
unit 由固件自己放。

### 4.2 离线结果（`verify.log` D 段）

在 `GX9卡-LUT直通`（LUTSTR=4）的**原卡字节**上，装好表后直接以 LR=`0x0403E07B` 调
`lut3d_relay`（等价于固件路径 B）：

| 断言 | 结果 |
|---|---|
| 返回到 `0x0403E07A`（回放调用者的返回地址） | PASS |
| flags=0 / value=0 / mode=0 | PASS |
| `sec+0`（unit）没被写 | PASS |
| 2916 字节节点区没被写 | PASS |
| 8 字节签名没被写 | PASS |
| `apfix` 恰好 +1；日志里也看得到 | PASS |
| 路径 B 不写表（`lut3d_writes` 不变） | PASS |
| 紧接着一次路径 A（LR=`0x0403F322`）→ flags=0x07 / mode=7 / 节点恢复 | PASS |

**边界（与 navv20 报告一致）**：固件在进入路径 B 的 apply 之前本来就会用 `0x0403F5BC` 清一次
section，所以我们的清零很可能是“防御性重复”。离线证明的是“apply 看到 0/0/0、节点/签名/unit
不被我们改”；**真机回放画面不染色仍需实测** —— 这正是 §5 第 4 步。

### 4.3 真机上怎么判（一条主判据 + 两个旁证）

主判据：**回放预览 == 电脑上的 JPEG**。LUTSTR=4 的文件是反相，那么回放也必须是反相。

旁证 1：`NOVAHOLD.LOG` 的 `apfix=` 在回放后增长 —— 说明回放确实进了 apply、并走了路径 B
（我们把 section 清回原厂）。不增长但预览也反相，不算失败：相机可能根本不在回放路径上
调 apply，那就没有第二次可套。

旁证 2：回放里换一张**没有 LUT**的旧照片看 —— 它本来就正常，不应被染色。这一条能区分
“回放套了 LUT”与“文件/缩略图本来就这样”。

---

## 5. 用户怎么验（6 步，完整版见 `out/lut-strength-test/怎么做.txt`）

| 步 | 动作 | 当场判据 |
|---|---|---|
| 1 | 插 `GX9卡-LUT直通-无LUT`，对“白纸黑字 + 彩色物”拍 1 张 → `ref.jpg` | 画面正常（这是基准） |
| 2 | 插 `GX9卡-强度0`，看取景、拍 `str0.jpg` | **应当正常**（不反、不灰） |
| 3 | 插 `GX9卡-强度2`，看取景、拍 `str2.jpg` | **应当灰蒙**（近均匀灰，不是黑白反转） |
| 4 | 插 `GX9卡-LUT直通`，拍 `lut4.jpg` → 按回放键看刚拍的这张 | **预览应与文件一致 = 反相** |
| 5 | 4 张 JPEG 拷到同一文件夹；把第 4 步的 `NOVAHOLD.LOG` 存成 `lut4.log` | — |
| 6 | `python out/lut-strength-test/check.py <文件夹> --ref <文件夹>\ref.jpg` | ref=正常、str0=正常、str2=半反相、lut4=反相 |

每张卡拍完都按住 Fn2 约 2 秒退出（`Restored: OK`）再关机拔卡 —— 这样最终日志一定落盘。

**判据一句话**：`强度0` 应正常、`强度2` 应灰蒙、`回放` 应与 JPEG 文件一致（都反相）。

---

## 6. `check.py`：用数字判“正常 / 反相 / 半反相”

### 6.1 算法

对每张 JPEG（相对参考图）：

- **平均亮度**：反相图的均值应满足 `mean + ref_mean ≈ 255`；50% 混合图应落在中灰 (~128)。
- **与参考图的相关系数**：先把两张图缩到 96×96，做 ±6 px 的整数平移搜索（手持有位移），
  在重叠区算 Pearson `r`。同场景负片 `r≈-1`，正常 `r≈+1`，平场 `r` 无意义。
- **亮度 std 比**：`std_img / std_ref`。50% 混合把亮度压成常数，比值 ≈ 0。
- 判定顺序：先判“平场”（std ≤ max(7, 0.30·ref_std) 且均值 55..200）→ 半反相；
  再判 `r ≤ -0.65` 且镜像轴偏差 ≤70（且 std 比 ≥0.45）→ 反相；
  再判 `r ≥ +0.65` 且均值差 ≤55（且 std 比 ≥0.65）→ 正常；
  否则 **无法判定**（并说原因），不猜。最后两个 std 门槛专门挡“还能辨认内容的淡反相/部分强度”，
  不让它冒充正常。
- 平场还要求色度与参考图对得上（`chroma_r ≥ 0.35`，参考图本身有色度结构时）——
  LUT 只动 Y，Cb/Cr 应原样保留；这样能把“50% 灰场”和“拍糊/拍空”区分开。
- 文件名约定：`ref*`/`str0` → 期望正常，`str2` → 半反相，`lut4` → 反相，自动核对。

用法：

```sh
python out/lut-strength-test/check.py D:\lut-strength-shots --ref D:\lut-strength-shots\ref.jpg
python out/lut-strength-test/check.py --selftest
```

退出码：0 = 每张都有判定且期望对得上；1 = 有“无法判定”或期望不符；2 = 参数/文件问题。

### 6.2 自检结果

**合成图（`selftest.log`）10/10**：

```
正常图 -> 正常          r=+1.000
反相图 -> 反相          r=-0.999
50% 图 -> 半反相        std=0.52, mean=127.8
平移 5/7 px 的反相图 -> 反相（对齐生效）
部分强度（75% 恒等 + 25% 反相）-> 无法判定
无关场景 -> 无法判定    r=-0.026
反相图均值 = 255 - 参考均值（117.0 + 138.0）
...
SELFTEST PASS 10/10
```

**真实相机照片派生集（`selftest-realphoto.log`）4/4**：以 `out/lut-jpeg-test/photos/control_1.jpg`
（前次实验的真实 GX9 无 LUT 照片）为参考，派生正常/反相/50% 三张：

```
lut4.jpg  反相    mean=175.9 std=51.7 r=-1.000
str0.jpg  正常    mean= 79.0 std=51.7 r=+1.000
str2.jpg  半反相  mean=127.5 std= 0.5 r=-0.259
check.py: 正常=2, 反相=1, 半反相=1, 无法判定=0
```

**拒绝瞎判**：把前次实验里**不同场景**的 `lut_on_1.jpg` 当测试图、拿墙面的 `control_1.jpg` 当参考，
`r=-0.527`，工具给“无法判定”并退出 1，而不是硬判成“反相”。

> 这些是**派生图**，不是一次新的真机拍摄；它们证明的是判据本身在真实相机的噪声/色调下工作。

---

## 7. 真机待验清单（这一轮没有回答的）

| # | 待验 | 期望 | 不符时说明什么 |
|---|---|---|---|
| 1 | `强度0` 取景/JPEG 是否正常 | 正常（等于无 LUT） | 仍反相 ⇒ 强度档没作用到表上（bug）；先留日志 `lutstr=0` |
| 2 | `强度2` 取景/JPEG 是否灰蒙 | 近均匀灰（std 很小） | 仍全反 ⇒ 强度没生效（等于 rung 4）；完全正常 ⇒ LUT 没上（查 `lutcard`） |
| 3 | 强度是否单调 | `0 < 2 < 4` 的对比度（0 正常、2 平灰、4 全反） | “淡反相” ⇒ 不是 50/50 线性混合，按实测改表 |
| 4 | 回放预览是否与 JPEG 一致 | 一致（都是反相） | 预览正常/文件反相 ⇒ 回放又套一次 LUT（或回放显示的是未染色缩略图） |
| 5 | 回放后 `apfix=` 是否增长 | 增长（进了路径 B） | 不增长但预览也对 ⇒ 相机不在该路径 apply，不算失败 |
| 6 | `强度0` 与“无 LUT 对照卡”是否几乎一样 | 一样 | 有可见差异 ⇒ 先查曝光/白平衡是否变了 |
| 7 | 相机 JPEG 是否把 rung 2 的表烘进去 | 平灰 | 若 JPEG 正常而取景灰 ⇒ JPEG 与取景走不同路径（新问题） |

**怎么留证据**：每张卡的照片 + 卡根 `NOVAHOLD.LOG` + 当时取景的肉眼描述（或手机拍屏）。
日志关键 token：`away=1 awaystate=pass awaylut=1 luthook=1 lutcard=1 lutstr=<rung> lutstrp=<pct>
lutf=<增长> apbl=<增长> apfix=<回放后增长>`。

---

## 8. 边界与风险

1. **机位必须固定**：`check.py` 能容忍 ±6 px 平移，但容忍不了换机位/换构图；参考图必须同场景。
2. **参考图要有层次**：参考图 std < 12 时工具直接拒绝（“换一个白纸黑字+彩色物的目标”）。
3. **50% 平场与“拍空”在数学上不可分**（都是平场）—— 所以协议要求有结构的目标，且工具用
   色度相关性再挡一道；没有参考图时只能判“半反相”，正常/反相会明确说“无法判定”。
4. **曝光/白平衡可能被相机轻微重估**：判定用相关性 + 宽松均值窗口，不要求像素一致；但若
   `|r| < 0.65`，工具会说“无法判定”，此时先固定曝光重拍。
5. **“淡反相”不是本实验的预期结果**：纯负片 + 线性混合必然是常数 32；若看到淡反相，说明
   强度语义与源码推演不同（或表不是纯负片），要按实测数据改，而不是改判据。
6. **回放的“正常”有两种可能**：①回放又套一次 LUT（负片→正常）；②回放显示的是未染色的
   缩略图/另一路预览。两者都违反“预览==文件”的验收，但机制不同：前者 `apfix` 会增长且
   明暗关系与文件互为负片；后者细节/构图可能不同。都要作为发现上报。
7. **本轮所有“已证”都是离线**（字节 + unicorn）；真机结论以 §5 的六步为准。

---

## 9. 复现

```sh
cd D:/deepseek-harness/default-workspace/nova-gx9

# 1) 生成两张强度卡（只读来源卡；桌面已有同名目录时会校验现有卡，要重写才加 --force）
python -B out/lut-strength-test/mk_cards_lutstr.py

# 2) 卡检查（navv28 自带检查器；也可由 verify 自动跑）
python -B port/gx9/navv28/check_cfg_navv28.py "C:/Users/Administrator/Desktop/GX9卡-强度0/NOVAHOLD.CFG"
python -B port/gx9/navv28/check_cfg_navv28.py "C:/Users/Administrator/Desktop/GX9卡-强度2/NOVAHOLD.CFG"

# 3) 判据工具自检
python -B out/lut-strength-test/check.py --selftest

# 4) 132 条离线验证（同时重跑上面两步并生成日志）
python -B out/lut-strength-test/verify_lutstr.py

# 5) 真实照片派生测试集（可选，重生成 selftest-imgs / selftest-mismatch）
python -B out/lut-strength-test/make_realphoto_selftest.py
```

---

## 10. 声明

- 本轮**没有上机**；两张卡与全部判据都是桌面/离线产物。说“强度 0 应正常、强度 2 应灰蒙、
  回放应与文件一致”是**判据**，不是实测结论。
- 本轮的脚本没有写 `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md` 与任何既有卡包；来源卡
  `GX9卡-LUT直通` 只被读取（其 CFG mtime 仍为 2026-12-12 10:08）。
- 离线证明的边界已在 §4.2 与 §8 写明：unicorn 证明的是“表/清零/签名/计数器”的行为，
  不能替代相机显示链与 JPEG 编码器的真机结果。
