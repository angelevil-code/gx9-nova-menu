# 拍出来的 JPEG 到底带不带我们的 LUT：一次判决实验（2026-12-12）

> 本文是 `reports/lut-capture-2026-12-12.md` 的**第一步**：先验证前提，不动一行载荷代码。
> 方法：**纯离线**。一张"亮暗完全反相"的 3D LUT + 两张只差一个开关的卡 + 一个用数字判读的脚本。
> 本轮**没有真机**，下文不出现"已上机"；凡是真机才能回答的，全部进 §6 未证清单。
>
> 没有改 `port/gx9/**`（没有新增载荷版本，用的还是 navv26 那张卡的总 BIN）、没有改 `repo/`、
> `_todo.json`、`CURRENT.md`、其他卡包。新文件都在 `out/lut-jpeg-test/` 和桌面两张新卡里。

---

## 0. 一页纸

| 问题 | 回答 | 证据 |
|---|---|---|
| 反相 LUT 生成成功没有？ | **成功**。`NOVALUT.BIN` 2948 B，`Y'=63-Y`、Cb/Cr 恒等，`sha256=6cbcb8ad…9408`；20 项自检全过；两份写法不同的打包实现（本轮桶式 / 项目已有 `tools/gen_lut_bin.py`）**逐字节相同** | §2、`mk_invert_lut.py --selftest` |
| 两张卡做过检查没有？ | **都过**。`check_cfg_navv26.py` 两张都 PASS；六键位 + KEYADDR 齐全；两张 CFG 各 477 B（≤512），且**只差 `LUTHOOK` 一行** | §3、`make_cards.py` 输出 |
| navv26 支不支持 `LUTHOOK=1` + `NOVALUT.BIN`？ | **支持，已用卡上的原始字节在 unicorn 里跑通**：`lutcard=1 lutstr=4 lutstrp=100 lutw=4`，两个已知 image section 都写进了 `flags=0x07 / mode=7` + 729 个反相节点 + 我们的签名 | §3.4，45 项断言 0 失败 |
| 判据一句话 | **同一场景、同参数各拍 3 张；把两组 JPEG 的亮度直方图做"镜像相关"：开组若是关组的明暗镜像（`corr(开,镜像(关))` 明显高于 `corr(开,关)`）→ JPEG 带 LUT；若两组几乎一样（`corr(开,关)` 明显高）→ 不带** | §4、`check_jpegs.py` |

**三个必须先说的前提修正**（都会让实验"看起来做了、其实白做"）：

1. **"取景时看屏幕应该是反相的"做不到。** navv 这一类载荷按住屏幕的整个期间，LCD 是
   **冻结帧 + 我们的菜单**，不是实时取景（代码：`nova_suppress()` 每帧一次 `navanav.c:1757-1762`、`st.suppressed++` `navanav.c:2035`；
   真机已验证：`reports/hw-flight-2026-12-06.md` L1 `idxflips=0`、L3"中文菜单出来了，右边固件
   画面也在"）。所以开卡的效果**在相机上根本看不到**，只能看 JPEG。这条不是小瑕疵：
   它顺手说明了"我们目前只有取景预览"这个说法**在我们的载荷上不可观测**（见 §5、§6）。
2. **`LUTSTR` 不能留默认 0。** navv26 的 `LUTSTR=0` 是**恒等表**（等于没有 LUT），只有 `4` 才是
   "卡上的表原样"（`navanav.c:600-603`、`lut_str.h:38`）。如果照抄总卡的 `LUTSTR=0`，即使相机真把
   LUT 烘进 JPEG，照片也是正常的 —— **直接把结论判反**。本卡写死 `LUTSTR=4`，并在 unicorn 里做了
   `LUTSTR=0 → 恒等表` 的对照（§3.4）。
3. **Fn2 要按住约 2 秒。** 这张卡的 `KEY_BACK=0x480` 本身包含 `0x400`（AF/AE 位），载荷会把它当成
   "Fn2+AF/AE 同时按住"的硬退出，按满 `EXIT_HARD_MS=2000` 才触发，然后再显示 2 秒还原提示
   （`navanav.c:274-275, 1952-1990`）。unicorn 里复现：`exit=hard restore=ok`。
   而且**退出就会把 LUT 段还原**（`lut_hook.c:432-448`），所以必须"边持屏边拍"，拍完才退。

---

## 1. 实验设计：为什么"纯亮度反相"能一锤定音

### 1.1 相机那条 3D LUT 的数学形状

section 的节点表是 729 个 6-bit 的 `(Y, Cb, Cr)` 三元组（`port/gx9/navv26/lut3d_lite.h`）：
输入一个像素的 YCbCr，到表里插值，输出三个通道。我们的表定义成：

```
Y'  = 63 - Y
Cb' = Cb
Cr' = Cr
```

三条性质决定了它是最强的探针：

1. **仿射**：`f(Y)=63-Y` 是仿射函数；三线性插值、四面体插值对仿射函数都是**精确**的
   （权重和为 1 且线性）。所以节点之间**没有插值误差**，不会像非线性 LUT 那样在中间被"抹平"。
2. **可分离**：Y 只依赖 Y 轴、Cb/Cr 是恒等。表里 729 个节点的 Y 只有 9 个不同值
   （`63,55,47,39,31,23,15,7,0`，每级 81 个），色度两轴完全不动 —— 这既是"颜色不变"的精确含义，
   也让打包时的轴序风险降到最低（两个色度轴在本表里可互换）。
3. **自逆**：连续作用两次回到恒等（`pack(invert∘invert) == pack(identity)`，自检里证了）。
   好处：这条表本身没有"方向歧义"；代价见 §6 第 4 条（双次作用的低概率盲点）。

视觉上：白纸变黑、黑字变白。**任何相机设置（曝光/白平衡/Photo Style）都做不出这种全画面反相**，
所以不会和"操作者不小心调了某个选项"混淆 —— 这是它比"蓝色 LUT"强的地方（FuchaZ 那张蓝色 JPEG
就还留有"是不是白平衡/胶片模式"的余地）。

### 1.2 为什么用"镜像相关"而不是"平均亮度"

对**中灰场景**，`Y'=63-Y` 得到的还是中灰：均值几乎不动。只用"平均亮度差"会漏判。真正变的是
**直方图的形状被镜像了**，所以判据是：

```
same   = corr(hist_开, hist_关)                         # 同一张画面
mirror = max_axis corr(hist_开, mirror(hist_关, axis))  # 互为负片
```

- 开组是关组的负片 ⇒ `mirror` 高、`same` 低；
- 两张卡拍的是同一张画面 ⇒ `same` 高、`mirror` 低。

JPEG 的亮度是 limited range（16..235），镜像轴在 **~125.5** 而不是 127.5，所以轴是**搜索**出来的
（100..160）并打印，不写死。直方图按 64 桶 + 5 桶平滑后再相关（原因见 `check_jpegs.py` 注释：
不平滑的话测到的是 DCT 噪声，不是影调）。

### 1.3 为什么必须"两张卡 + 同一场景"，而不是一张卡开关两次

开关只存在于卡上（`NOVAHOLD.CFG`），改一次要重启一次；重启就意味着两次拍摄之间有时间间隔、
光线可能变。两个物理卡把"变量"压到只剩 `LUTHOOK` 一行，且**两张卡同一次上电流程**完全一样
（同样 5 个文件、同样 CFG 结构、同样 NOVALUT.BIN 在场），对照组的可比性是结构性的，不是靠人守。

### 1.4 场景要求（这条不满足，工具会拒绝下结论）

- 必须有**明暗层次**：白纸 + 黑物 + 一个彩色物体，白纸占画面约 1/4。纯灰墙不行 —— 上面已说
  中灰反相还是中灰。
- 场景**不能是明暗对称**的（比如纯黑白棋盘、均匀渐变）：那种场景的直方图本身就是自己的镜像，
  两种假设不可分。`check_jpegs.py` 会算 `sym = corr(hist_关, mirror(hist_关))`，`sym>0.90` 直接
  回 `cannot-tell` 并说明原因。
- 合成图的自检见 §4.2：真实反相 → `mirror=0.942 / same=0.150`；正常对正常 → `same` 高。

---

## 2. 生成器：`NOVALUT.BIN` 的每个字节怎么来的

生成器：`out/lut-jpeg-test/mk_invert_lut.py`（自带 `--selftest` / `--inspect` / `--explain`）。
产出：`out/lut-jpeg-test/NOVALUT.BIN`，**2948 B**，
`sha256=6cbcb8adf831fc1e98487cf766de462169bf1311022e4171da099f599d189408`。

### 2.1 表（729×3）

按项目约定的表序 `index = (iy*9 + icb)*9 + icr`，先造恒等表（与 `lut3d_identity_lut()` 同式：
`min(8*i,63)`），再把 Y 换成 `63 - Y`，Cb/Cr 不动。注意 6-bit 恒等表在 `iy=8` 处是 **63 而不是 64**
（NOVA 自己就这么夹的），所以反相后 `iy=7→7`、`iy=8→0`，最高一档间隔是 7 而不是 8 —— 这是表格式
的固有量化，不是错误。

### 2.2 节点打包顺序（独立实现 + 交叉验证）

硬件顺序是 8 个奇偶子格 `d=0..7`，每个子格里再按 8 个"格面"分组（顺序 `{0,4,1,2,5,6,3,7}`），
各 `d` 的节点数是 `125/100/100/80/100/80/80/64`（和 729）。

C 里的写法是三层嵌套循环（`port/gx9/navv26/lut3d_lite.c:9-30`，与 `repo/developer/src/lut3d.c`
逐字节同源）。生成器**没有照抄那个循环**：它把 729 个三元组先按 `(奇偶 d, 格面 m)` 分桶，
桶内按 `(i,k,j)` 排序（这正是 C 循环在一个桶内的顺序），再按 `(d, grp_order)` 顺序输出。
两种写法得到的字节**完全一致**；并且又和项目里已有的另一份实现 `tools/gen_lut_bin.py`
（`pack_nodes()` / `build_file()`）做了**整文件逐字节对比**：

```
pack_nodes equal: True    2916 2916
whole-file equal (tools/gen_lut_bin.build_file): True
sha256: 6cbcb8adf831fc1e98487cf766de462169bf1311022e4171da099f599d189408 (两份相同)
```

### 2.3 32 B 头（`lut_hook.c:278-297` 的 `parse_card()` 逐条对应）

| 偏移 | 字节（本文件） | 值 | 来源 / 校验 |
|---|---|---|---|
| 0x00 | `4e 56 4c 55 54 42 49 4e` | `"NVLUTBIN"` | `lut_hook.c:278-284` |
| 0x08 | `01 00` | u16 version = 1 | 必须恰好 1 |
| 0x0A | `20 00` | u16 header size = 32 | 必须 32 |
| 0x0C | `d9 02 00 00` | u32 nodes = 729 | 必须 729 |
| 0x10 | `07 00 00 00` | u32 mode = 7（custom） | 必须 7 |
| 0x14 | `07 00 00 00` | u32 flags = 7（b0 开、b1 Y 走表、b2） | 必须 7 |
| 0x18 | `4e 56 49 54` | u32 serial = `0x5449564E` | 落进 section 的 `+0xB70` 签名 |
| 0x1C | `ec 30 4e e2` | u32 crc32(0x20..0x0B83) = `0xE24E30EC` | 必须与实算相等 |
| 0x20 | `3f 00 00 00` | node 0：`Y'=63, Cb=0, Cr=0` | 729×{u16 Y', u16 Cr'\|Cb'<<6} |
| 0x24 | `3f 00 10 00` | node 1：`Y'=63, Cb=0, Cr=16` | …… |
| 0x0B80 | `07 00 38 0e` | node 728：`Y'=7, Cb=56, Cr=56`（(7,7,7) 格点） | 最后 4 B |

serial 为什么选 `0x5449564E`（文件里是 ASCII `NVIT`）：固件在 mode==7 时会先比较 `+0xB70` 的签名，
**相同就跳过上传**（`reports/lut-capture-2026-12-12.md` #14）。这个值既不等于恒等表的
`0x4E564C31`，也不等于 navv21 测试卡的 `0x4E563236`，所以不会被"看起来一样"挡掉。
（我们的 relay 本身无条件写，但**拍照那一路的 committer 不是我们的**，所以这个保险不省。）

### 2.4 自检（20 项全过）

```
mk_invert_lut selftest: 20 checks, 0 failed
Y' histogram: 0:81, 7:81, 15:81, 23:81, 31:81, 39:81, 47:81, 55:81, 63:81
bytes 0..47: 4e 56 4c 55 54 42 49 4e 01 00 20 00 d9 02 00 00 07 00 00 00 07 00 00 00
             4e 56 49 54 ec 30 4e e2 3f 00 00 00 3f 00 10 00 3f 00 20 00 3f 00 30 00
```

覆盖：长度 2948；magic/version/hdr/nodes/mode/flags/serial；CRC 覆盖范围恰好是 0x20..0x0B83；
每个节点的 `Y'==63-Y` 且 Cb/Cr 与恒等节点相同；打包两次回到恒等；8 个奇偶块的大小
`125/100/100/80/100/80/80/64`；每个格点被访问且仅被访问一次；节点字全部在范围内（Y≤63、
`Cr|Cb<<6`≤4095）。

**这不是新载荷版本**：文件格式、路径、校验全是 navv26 已有的（`lut_hook.h:65-69`），
只换了表里的数；载荷一个字节没动（卡上的 `GX9LDR.BIN` 与总卡**同 hash**，见 §3.1）。

---

## 3. 两张卡

### 3.1 文件清单（桌面，可直接拷到两张 SD 卡根目录）

`C:\Users\Administrator\Desktop\GX9卡-判LUT-开` 与 `…\GX9卡-判LUT-关`，各 5 个文件：

| 文件 | 大小 | sha256（两卡相同，除 CFG） |
|---|---|---|
| `GX9LDR.BIN` | 266844 | `3c1df6ae…37f2`（== `out/GX9LDR_NAVV26.BIN` == 总卡上的那个） |
| `NOVAHOLD.CFG` | 477 | 开 `6c478a2e…ec36` / 关 `ee924ce8…6c7a` |
| `NOVALUT.BIN` | 2948 | `6cbcb8ad…9408`（反相表，两张都有） |
| `NOVALANG.BIN` | 75008 | `7a5365dd…fc1f`（== 总卡的语言包） |
| `怎么做.txt` | 10817 | `53f6f48a…1c73`（上机步骤，两张相同） |

完整清单在 `out/lut-jpeg-test/cards-manifest.txt`。复现：`python out/lut-jpeg-test/make_cards.py`。

### 3.2 CFG：只差一行

开卡 `NOVAHOLD.CFG` 全文（关卡把 `LUTHOOK=1` 换成 `0`，其余逐字节相同）：

```
# GX9 JPEG-LUT test: only LUTHOOK differs (1/0)
HOOK=1
DRAW=1
PROBE=0
FRAMES=6000
HOLD=0
SETTLE=3000
OSDOFF=1
MUTEKEY=0
REAL=0
P9REAL=0
P9L1=1
P23L1=1
P0L1=1
KEYADDR=0x062191A8
KEY_UP=0x08
KEY_PREV=0x40
KEY_DOWN=0x10
KEY_NEXT=0x20
KEY_SET=0x1000
KEY_BACK=0x480
UIHOOK=0
UIQ=0
UITEST=0
LUTPROBE=0
LUTHOOK=1
LUTSTR=4
L1A2STEP=0
WHITELIST_STRICT=0
SUBMIT_GUARD=0
GUARD_WIN=1
GUARD_MEASURE=0
PSTYLE_PROBE=0
PSTYLE_ITEM=0x001F
PSTYLE_VALUE=0x0000
UNINSTALL=0
FUSE=0
SAFE=1
IDGATE=1
```

`diff` 结果只有两行：`-LUTHOOK=1` / `+LUTHOOK=0`（`make_cards.py` 输出里断言了这一条）。

**每个关键值的理由**：

| 键 | 值 | 为什么 |
|---|---|---|
| `LUTHOOK` | 1 / 0 | 唯一的实验变量：装不装那两个 apply 钩子 |
| `LUTPROBE` | 0 | 只读探针会和引擎抢同一个钩子；本实验要的是"写"，不是"看"。探针留给下一步 |
| `LUTSTR` | 4 | **必须**。0=恒等表（假阴性陷阱），4=卡表原样（100%）。两张卡都写 4（关卡是死值，不读） |
| `REAL`/`P9REAL` | 0 | 载荷全程不写任何相机设置（`page0_live.c:800` 的 `p0_real_on` 门直接返回 0）。两次拍摄的"同参数"靠这个兜底 |
| `FRAMES` | 6000 | 载荷的 `MAX_FRAMES`（`navanav.c:309`）。**写更大反而更糟**：`cfg_num()` 超范围会整条丢弃，回落到默认 300 帧（约 20 秒） |
| `HOLD` | 0 | 不做时间自动释放；释放只由 Fn2 / 帧预算触发 |
| `NOVALUT.BIN` | 两张都有 | 关卡 `LUTHOOK=0` 时载荷**不会打开**这个文件（`navanav.c:3180`），放着只是为了证明"唯一差别是那一行" |
| `SAFE`/`IDGATE` | 1 | 沿用总卡：读-only 的门，卡上没 `GX9SAFE.TXT` 就不会拦 |
| `SUBMIT_GUARD` | 0 | `REAL=0` 时根本不提交，开着只是多一条会报 `guard=ok` 的空转路径；两张卡一致即可 |

### 3.3 卡检查（`port/gx9/navv26/check_cfg_navv26.py`，未改这个检查器）

两张卡都 `PASS`（不带 `--profile`，因为本次的组合不属于 main/off 任何一个 profile；检查器本身
仍然逐条查了：≤512 B、每行 `KEY=VALUE`、每个键都是本载荷解析的、KEYADDR=`0x062191A8`、
六个实测键掩码 `0x08/0x40/0x10/0x20/0x1000/0x480`、每个值在载荷强制的范围内、navv26 的十个开关
都拼写出来、EXITWATCH 合法）。另外 `make_cards.py` 自己再断言一遍 6 键位 + KEYADDR + `LUTSTR=4`
+ `REAL=0` + 两卡只差一行。

### 3.4 `verify_card_lut.py`：拿**卡上的原始字节**在 unicorn 里跑，45 项断言 0 失败

这是本轮最硬的一条：不是读源码推断，而是把 `GX9LDR.BIN` / `NOVAHOLD.CFG` / `NOVALUT.BIN`
**按卡上的样子**塞进 navv26 的 unicorn 机器（`port/gx9/navv26/navv26_harness.py`），跑 `entry()`，
再按 `怎么做.txt` 的按键顺序一步一步按。关键断言：

```
OPEN 卡：verdict=HOOKED；lutst=1（钩子装上且 active）；lutcard=1（文件被 parse_card 接受）；
         lutstr=4 lutstrp=100；lutlive=1；g_lut3d_pack[1] 与 g_lut3d_card_pack 都是那 1458 个反相字；
         —— 六次翻页落在 page 6（Looks）；SET/▼/SET → g_lut3d_on=1；再 ▼/SET/▼/SET → g_lut3d_sel=1；
         两个已知 section（kind 0 slot 0 / kind 1 slot 0）都是 flags=0x07 value=0 mode=7，
         729 个节点 = 反相表，签名 = 4e 56 49 4c 54 58 33 4c；
         人为触发一次被改造的 apply 分支 → relay 真的又写了一次 section；
         Fn2（硬退出）后 section mode 回 0、站点字回 0xfb37f7ff、lutrel=0、最终日志 lutsel=1 lutw=4 apbl=1（apbl 在真机上由真实 apply 累计，§6 #2）
CLOSE 卡：verdict=HOOKED；日志里没有任何 lut 字段；apply 站点未打；两个 section 仍是 0/0；lut3d_card_ok()==0
负对照 1：把 NOVALUT.BIN 的 CRC 改一个字节 → lutcard=0 lutcardwhy=0x68，section 不写（证明文件真的被校验）
负对照 2：同一张开卡、只把 LUTSTR 改成 0 → 生效表变成恒等表（证明 §0 第 2 条那个陷阱是真的）
负对照 3：把 LUTSTR 整行删掉 → 仍是默认 4（100%），只有显式写 0 才坏
```

复现：`python out/lut-jpeg-test/verify_card_lut.py`（约 10 秒）。

---

## 4. 判读工具：`out/lut-jpeg-test/check_jpegs.py`

### 4.1 每张给什么数

均值、标准差、p05/中位/p95、暗部占比（<32）、亮部占比（>224）、色度能量（Cb/Cr 偏离 128 的均值）、
16 桶直方图（人看），以及内部 64 桶直方图（算相关用）。

### 4.2 两组给什么结论

```
corr(开, 关)            # 同一张画面
corr(开, 镜像(关))      # 互为负片（镜像轴在 100..160 里搜出来并打印）
```

- `mirror > same + 0.15` 且 `mirror > 0.60` → **carries-lut**（JPEG 带 LUT）
- `same > mirror + 0.15` 且 `same > 0.60` → **no-lut**（JPEG 不带）
- 场景无层次（std<10）、或场景明暗对称（`sym>0.90`）、或两个相关都平庸 → **cannot-tell**，并说明原因
- 另外打印组内三张的极差：>8 灰阶就警告"机位/光线变了"（同一场景三张不可能差这么多）

自检（7 项全过，用合成图）：

```
合成"真实反相"组 vs 正常组：mirror=0.942  same=0.150  → carries-lut
两个正常组之间：                                  → no-lut
纯灰墙：                                          → cannot-tell（拒绝下结论）
```

复现：`python out/lut-jpeg-test/check_jpegs.py --selftest`

---

## 5. 两种结果各自意味着什么、下一步做什么

### 5.1 结果 A：开卡那 3 张是反相（`carries-lut`）

**意味着**：`reports/lut-capture-2026-12-12.md` §0.1 的"硬冲突 #3"（没有独立编码通路）在
**现象层面被推翻** —— 拍照 develop 那条链确实消费了我们写在 image section 里的表（至少在这条
路径、这个 slot 上）。也就是说：
- H1（section 每次 develop 重建、把我们写的覆盖掉）在本场景下**不成立**，或重建之后又有一次
  apply 把它推回去；
- H2（两个硬件 bank，显示只推了 unit 0）在本场景下**不足以挡住 JPEG**；
- "我们目前只有取景预览"这个前提**错误**，而且错得比想象的更彻底（见 §5.3）。

**下一步（不需要改代码）**：
1. 先**复测一次**同样的两张卡（换一个场景，仍然有明暗层次），确认不是一次性的。
2. 把强度档改成 `LUTSTR=2`（50%）再拍一组：如果是"真·表驱动"，开组应当**落在正常与反相之间**
   （镜像相关会掉、同一相关会升），这能把"相机真的按表算"和"某个自动曝光/自动影调碰巧造成反相"
   区分开 —— 这是结果 A 唯一可能的替代解释，必须排除。
3. 只有在 1+2 都成立之后，才把 `lut-capture` 报告 §0.3 的"4 B BL 站点（`0x041D0CC4`）"改动**撤销/降级**，
   并把 `CURRENT.md` 里"拍照不带 look"的表述改掉（**那一步要 lead 拍板，本轮不动**）。
4. 补一条：既然 LCD 全程冻结，**用户根本看不到 LUT 预览**（§5.3），产品话术要一起改。

### 5.2 结果 B：开卡那 3 张正常（`no-lut`）

**意味着**：拍照链（`0x04051C7E → 0x040513BC → 0x041D09C0 → 0x041C7E80`）拿到的 section 不是
我们写的那一块，或者被重建后又被编码器读走 —— 与 `lut-capture` 报告 §0.2 的 H1/H2 一致，"预览有 JPEG 没有"
这个前提在**现象上**得到我们自己的证据支持（第一次一手观察）。

**下一步**（顺序不能反）：
1. **先做只读探针**：把卡的 `LUTPROBE=1 LUTHOOK=0`（同一个 navv26 BIN，只改 CFG 的两行）跑一次，
   拍几张，看 `NOVAHOLD.LOG` 里的 `lutlrn=` / `lutlr=`：拍照那一路的 apply 到底有没有被调用、返回
   地址是哪一个（`0x0403F322` 还是 `0x0403E07A`）。这一步不写任何字节。
2. 探针结果决定改哪里：若拍照路径**根本不进** apply，就执行 §0.3 的 `0x041D0CC4` relay（同时覆盖
   H1 的时机与 H2 的 bank）；若进了 apply 但 JPEG 仍不带，先查 serial/时序（H3），不要先改代码。
3. 改完用**本轮同样的两张卡 + 同样的判据**复测（`NOVALUT.BIN` 不用变，这正是反相表的价值：
   同一把尺子量前后）。

### 5.3 顺带被证实的一条（两种结果都成立）

**navv26 在持屏期间不可能显示 LUT 预览。** LCD 是冻结帧（本轮 §0 第 1 条的代码 + 真机证据）。
所以：
- "预览有、JPEG 没有"**无法用我们的载荷观测**；novax9 的 issue 是 C 级，FuchaZ 的蓝 JPEG 是 B 级，
  两者都不是我们的观察 —— 本轮把这条彻底钉死；
- 如果结果 A 成立，则 LUT **只**在"持屏期间拍下的照片"里可见，产品上等于不可用（用户没法构图）；
  如果结果 B 成立，则 LUT 在**任何地方**都看不到。**两种结果都指向同一件事：持屏期间的可视化
  是一个独立的产品缺口**，与"JPEG 带不带 LUT"是两个问题，别混在一起改。

---

## 6. 未证清单（本轮没有真机，以下全部未证；每条写了"怎么才能证"）

| # | 未证的事 | 为什么重要 | 怎么证 |
|---|---|---|---|
| 1 | 持屏期间按快门，相机是否真会拍 | 整个实验的前提 | 真机跑一次，数存储灯/照片数；失败就记现象（这本身是重要观察） |
| 2 | 真机 `lutf>0`（apply 在持屏期间被调用） | 若为 0，section 从没被推过，实验无效 | 看日志 `lutf/lutr/apbl` |
| 3 | 反相在**真 JPEG** 上是否仍呈镜像 | 拍照链可能还有 tone curve / 锐化 / 降噪，会让镜像"变形" | 判据给的是相关系数余量；结果贴出来看 `mirror` 与 `d_mirror`，必要时人工看图 |
| 4 | 双次应用把反相抵消（自逆的盲点） | 若相机在两处各应用一次，rung 4 会**精确**回到恒等、JPEG "正常"，被判成 no-lut | 极低概率；`LUTSTR=2` 复测可识别（一次=50% 混，两次=75%，不是"正常"） |
| 5 | `EXIT_HARD` 的 0x480 掩码在真机上的实际手感（单按是不是就等于组合） | 决定"按 2 秒"还是"短按" | 真机按一次看是否出现还原提示；两种都写进了 `怎么做.txt` |
| 6 | 相机 JPEG 是否有自动影调/亮度归一化 | 有的话会削弱镜像 | 两张卡的均值差 + `LUTSTR=2` 那组 |
| 7 | 卡在相机 FAT 上的读取（`NOVALUT.BIN` 2948 B 整读） | 读不到就 `lutcard=0` | 日志 `lutcardwhy`（0x68/0x69 的区分已经在代码里） |
| 8 | `KEYADDR`/六键位在真机仍成立 | 菜单按不动就等于没做 | 日志 `keybad=0 keys>0` |
| 9 | 两张卡之间"同参数"是否真的没变 | 判据的第一前提 | 人守 + 组内极差警告 + 两张卡的日志都发回 |
| 10 | novax9 issue / FuchaZ Flight 2B2 的证据 | 仍是 C/B 级旁证，本轮没有升级它们 | 本轮实验若成功，直接用我们自己的 A/B 级结果替代 |

---

## 7. 复算与环境

全部离线，命令（工作区根目录）：

```bash
python out/lut-jpeg-test/mk_invert_lut.py --selftest          # 20 项，LUT 的数学与格式
python out/lut-jpeg-test/mk_invert_lut.py --explain           # 逐字节表
python out/lut-jpeg-test/make_cards.py                        # 两张卡 + check_cfg + 只差一行
python out/lut-jpeg-test/verify_card_lut.py                   # 45 项 unicorn 断言（卡上的原始字节）
python out/lut-jpeg-test/check_jpegs.py --selftest            # 7 项，判据自检
python out/lut-jpeg-test/check_jpegs.py "D:\判LUT\开" --ref "D:\判LUT\关"   # 真照片（上机后）
```

一次性跑完并落盘：`out/lut-jpeg-test/selftest-all.log`（本轮 89 PASS / 0 FAIL）。
环境：Python 3.14.3、unicorn 2.1.4、Pillow 12.1.1。

**证据等级**：本文的"A 级"指能用本仓库脚本重算的（LUT 字节与 CRC、CFG 校验、navv26 载荷在 unicorn 里的行为）；"B 级"指项目既往真机记录（`reports/hw-flight-2026-12-06.md` 的冻结帧）；
本文没有 A/B 级的新真机数据 —— 那正是本轮要请人去做的事。

---

## 8. 与 `lut-capture-2026-12-12.md` 的关系 / 下一步

- 那篇报告 §0.3 的"最小改动"（`0x041D0CC4` 一处 4 B BL）**前提已变成待测**：本轮把"JPEG 带不带"
  做成了一个 6 张照片 + 一条命令就能回答的问题。**在真机跑完之前不要动载荷。**
- 真机跑完的当天就能出结论：结果 A → 不改代码，改表述并查 `LUTSTR=2` 的线性；结果 B → 先探针
  （`LUTPROBE=1`，只读）再动 `0x041D0CC4`。
- 本轮新增的**可复用**结论（与 JPEG 无关，立刻生效）：
  1. `LUTSTR` 的 0/4 语义是卡级陷阱，任何"用 navv26 试 LUT"的卡都必须写 4（或整行删掉，默认也是 4）；
  2. `FRAMES` 超过 6000 会被静默丢弃、回落 300 帧；
  3. `KEY_BACK=0x480` ⊇ AF/AE ⇒ Fn2 等于"硬退出"，要按 2 秒；
  4. 退出即还原 LUT 段，所以任何"看 LUT 效果"的操作窗口都只有持屏期间；
  5. 持屏期间 LCD 是冻结帧，"预览有 LUT"在我们的载荷上**不可观测**。
