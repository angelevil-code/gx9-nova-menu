# NOVA for GX9 — 移植报告

> 2026-12-05 · 目标机型 DC-GX9（MC282，官方固件 V1.5）· 上游 `frxncyyy/nova`@main
> 结论一句话：**机制全部打通并逐条实测；只剩一把 16 字节钥匙（只能从相机 RAM 里读），拿到后 3 条命令出 GX9 payload。**

---

## 1. 先看这张表

| 问题 | 答案 | 证据 |
|---|---|---|
| 上游支持哪些机型 | GX80 / GX85 / GX7 Mk II，固件 v1.2 与 v1.3 **两版**（不是 DMC-GX8；但你口中的"gx8 系列"就是这个） | `repo/README.md:29-38`、`repo/developer/DEVELOPERS.md:§10` |
| GX9 固件包找到了吗 | 找到了，**Panasonic 官方 V1.5**，与页面标称字节数一致 | `fw/GX9__V15.zip` 100,196,752 B；`GX9__V15.bin` 102,538,240 B，sha256 `c08354c9…f5b801` |
| 容器结构搞清了吗 | 搞清了，GX9/GX80/GX8 三机型交叉验证 | `reports/upd-format.md`；`kit/gx9info.py verify` → GX9 17/17、GX80 12/12、GX8 13/13 |
| 加密方式搞清了吗 | 搞清了：**5-round AES-128-CBC**，每节独立 IV，长度不变 | 用公开 key 在 **GM5 8/8 + GM1 6/6 节**上解密并命中容器内明文 SHA-256 |
| GX9 明文拿到了吗 | **没有**。key 是机型驻留的，只在运行中相机的 RAM 里 | `reports/key-candidate-search.md`：175 个候选 / 362 次 oracle，0 命中；三个公开项目都刻意不发布 key |
| GX9 地址映射做了吗 | 做不出（需要明文）。映射器写好并在 GM1↔GM5 上实测 | `kit/mapgen.py`；`reports/mapgen-validation.md`（精度 93.2%） |
| GX9 地址能直接用现在的吗 | **不能**。NOVA 现在的 4 个地址锚点全压在 GX9 的 program 段里 | `reports/gx9-memory-map.md`；`out/gx9_memplan.json` |
| 构建链能用吗 | 能用，clang/lld 23.1.7 装好，上游默认构建跑通 | `reports/toolchain.md`、`reports/toolchain-proof.txt` |
| 现在能刷吗 | **不能**，而且**不应该**：没有经核验的 GX9 地址，不许上机 | `port/gx9/build-gx9.sh` 无 map 直接 exit 2 |

---

## 2. 上游到底长什么样（摸清的结论）

NOVA 是"卡上跑一段 ARM Thumb payload、hook 固件函数"的实时 mod。移植它等于**给另一台相机重做一张地址表**：

| 依赖面 | 规模 | 出处 |
|---|---|---|
| 硬编码固件地址（上游 v1.2→v1.3 全量清单） | **917 条唯一地址** | `repo/developer/tools/port13/addrmap_v12_v13.tsv` |
| 源码里的原始 literal | 2480 处 / 1255 个唯一值 | `reports/nova-port-spec.md:§2.2` |
| 执行重定向 hook（BL/B.W 改写） | **19 个** | `reports/nova-port-spec.md:§3.3` |
| 指令形态替换（不跳转） | 6 个 | 同上 §3.4 |
| 静态 unhook 表（回滚保护站点） | **68 个** | `repo/developer/src/unhook_tab.inc:6` |
| 带原字节校验的地址 | 122 条 | addrmap `orig_checks_in_source` 列 |
| NOVA 自身链接基址 | `NOVA.BIN@0x80c000`、payload `@0x800000`、上界 `0x910000` | `repo/developer/nova.ld:13`、`build.sh:18` |

**关键判断**：上游的 `port13` 工具链之所以能机械重写 917 个地址，是因为 v1.2→v1.3 是"同一份源码编译两次"，地址只有分段平移。**GX9 是另一台相机，没有第二份 GX9 镜像可以做平移锚点**——所以只能靠函数指纹匹配 + 人工复核。这条事实决定了工作量，也决定了"拿到 key 也不能一键完工"。

细节见 `reports/nova-port-spec.md`（1045 行施工图，每条带 `文件:行号`）。

---

## 3. 交付物

### 3.1 固件容器工具包 `kit/`（可独立使用，零依赖除 numpy）

```bash
python kit/gx9info.py info     fw/GX9__V15.bin     # 36 节段表（名/偏移/大小/load/type/IV/摘要）
python kit/gx9info.py verify   fw/GX9__V15.bin     # 16 项不变量 + 明文节 SHA-256
python kit/gx9info.py decrypt  fw/GX9__V15.bin --key <32hex> --out out/gx9_dec
python kit/gx9info.py selftest                     # FIPS 向量 + GM5/GM1 真固件解密
```

- `kit/upd.py`：容器模型（头部字段、92 B 目录记录、`payload_rel + 0x200` 换算、每节明文 SHA-256、IV）
- `kit/aes5.py`：5-round AES-128-CBC。纯 Python 参考实现 + NumPy 批量实现（**15 MB/s**），两者交叉校验；FIPS-197 向量通过
- `kit/__init__.py`、`kit/memplan.py`、`kit/mapgen.py`、`kit/gensdk.py`
- 容器结构与独立实现 `iampaulc/open-camera-firmware` 的 `brands/lumix.mjs` **逐字段一致**（这是外部交叉验证，不是我自己的单一口径）

### 3.2 跨机型函数映射器 `kit/mapgen.py`

Thumb-2 线性扫描 → 函数边界（prologue / `bl` 目标）→ **位置无关的 token 归一化哈希**（屏蔽立即数、分支目标、字面量池）→ 字符串引用作为第二证据 → 三档 `high`/`medium`/`REFUSE`。

在 GM1 与 GM5 的 `armcode`（各 3.4 MB，字节差异 88.2%）上实测：

| 指标 | 数值 |
|---|---|
| 识别函数 | GM1 15,888 / GM5 16,145 |
| 匹配对 | 9,143（high 8,885 / medium 258） |
| 独立字符串 oracle 抽样 | 117 个函数 |
| **精度** | **93.2 %**（109/117） |

结论写进 `reports/mapgen-validation.md`：**93 % 不足以直接上机**，映射器只能做"候选生成"，`medium`/`REFUSE` 必须由第二道证据（反编译对比、仿真器单步、真机确认）过一遍。这也是 `build-gx9.sh` 只要看到一行非 `high` 就 exit 2 的原因。

### 3.3 GX9 内存规划 `kit/memplan.py`

把 GX9 的 36 个段按 `load..load+size` 铺开，找合法空洞并验证 NOVA 的占用需求：

- **现在的 NOVA 地址全废**：`0x80c000`、`0x800000`、FAR `0x7dd300..0x800000`、上界 `0x910000` 全部落在 GX9 `program`（`0x80000..0x9F0000`，9.9 MB）**内部**——照抄会覆盖固件正在执行的代码。
- 选定候选：空 hole `0x9F0000..0xC40000`（2.31 MB），slot `0x9F0000..0xB33000`（1.32 MB），与所有 36 段无交集。
- 附带风险：`osdover@0x1e00000` 会被上游 `extract_addrs.py` 的 `region()` 误判成 `ram` 并被主动改写 → 已列入必须 `noaddr` 的区域（`reports/gx9-memory-map.md`）。

### 3.4 移植流水线 `port/gx9/`（fail-closed）

```bash
python port/gx9/pipeline.py --check        # 现在缺什么，一眼看到底（exit 2）
python port/gx9/pipeline.py --dry-run      # 用 GM1→GM5 把整条机制跑一遍
python port/gx9/pipeline.py --key <32hex> --gx80-plain <dir> --out out/gx9_port
bash    port/gx9/build-gx9.sh --map out/gx9_port/gx9_addrmap.tsv --sdk out/gx9_port/sdk/gx9.h
```

`build-gx9.sh` 的四道闸：没有 map/SDK → exit 2；map 里出现任何 `REFUSE`/`medium` → exit 2；`kit/gensdk.py` 把未解析符号写成 `#error`（实测：生成的头部在 `clang --target=armv7a-none-eabi -mthumb` 下能编译）；选址与固件段重叠 → `test_memplan.py` 拦。

---

## 4. 唯一的硬阻塞：GX9 的那把钥匙

证据链（每一环都能复核）：

1. GX9 包里 27 个 `type=3` 节熵 ≈ 7.99（16 KB 采样），`type=2` 节是明文 0x00/0xFF —— 只有代码段被加密（`reports/upd-format.md`）。
2. 用 GM5/GM1 的**公开** key 能逐节解密并命中容器里存的明文 SHA-256（GM5 8/8、GM1 6/6）→ 算法与 IV 用法确定。
3. 拿同样的算法打 GX9：0 命中；换 175 个候选 key、362 次 oracle 试验：0 命中（`reports/key-candidate-search.md`）。
4. 三个独立公开项目都**只发布方法、不发布 key 值**：
   - `flickering-star/lumix-firmware-research` → `docs/gx9-firmware-decryption.md`：key 在主程序偏移 `0x8d0284`（服务地址 `0x84750284`），"key value and plaintext outputs remain local"
   - `gavenomix/lumix-gx8-usb-service` → "No AES key value, no decrypted firmware"
   - `iampaulc/open-camera-firmware` → GM1/GM5 有 key（`keys.json`），GX9 这一类 `encMode=3` 明确写 "Read-only … needs --key"，并在 README 里公开征集硬件 dump 来解锁
5. 官方固件被 ECDSA P-256 签名保护，签名不泄露 key；AES-128 的 key 空间是 2^128。

→ 结论：**不接触一台真实的 GX9（或别人的 RAM dump），拿不到 GX9 明文**。这不是"再试几个字典"的问题，换信息源才有意义。

取 key 的完整步骤（含 service 模式按键、地址、校验命令）在 **`reports/gx9-key-runbook.md`**：维修手册 §6.1 的 `Playback + AF/AE LOCK + →` 开机进 service，`04da:2370`，`0x5c` 读 1 KiB 块取 `0x84750200`，key 在 `+0x84`，用 `sha256(key)==527bb069…31ac9b` 自检。全程只读。

---

## 5. 已经实测过的数字（全部可复跑）

| 项 | 结果 | 复跑命令 |
|---|---|---|
| 容器不变量 | GX9 17/17、GX80 12/12、GX8 13/13 PASS | `python kit/gx9info.py verify fw/...` |
| 密文算法 | **GX80 21/21**、GM5 8/8、GM1 6/6 节 SHA-256 MATCH（GX80 key 就写在 `repo/installer/gx80inst/rebuild.py:19`） | `python tests/test_aes5.py` |
| AES 核心 | FIPS-197 向量 PASS；纯 Python==NumPy | `python kit/aes5.py` |
| 错误 key | 必须被拒（GX9 零 key → 报错） | `python tests/test_aes5.py` |
| 负向容器 | 改 1 字节明文 → 校验 FAIL | `python tests/test_upd.py` |
| SDK 生成 | 未解析符号 → `#error` + exit 2；完整 map → 生成的头部可编译 | `python tests/test_gensdk.py` |
| 选址 | 与 36 段零重叠 | `python tests/test_memplan.py` |
| 映射器 | 15,888/16,145 函数，9,143 对，精度 93.2 % | `python tests/test_mapgen.py` |
| 上游构建 | 默认 v1.2：602,676 B，`_end 009009ac`（-O2）；test flavour 在上游 -O3 下越界，已归因 | `reports/toolchain.md` |
| 流水线 fail-closed | 缺 key/map → exit 2 并列出缺项 | `python port/gx9/pipeline.py --check` |

一键全跑：`python tests/run_checks.py`

---

## 6. 拿到 key 之后的路线（3 条命令 + 2 道人工关）

```bash
# 1) 解 GX9 + 建映射 + 生成 SDK
python port/gx9/pipeline.py --key $KEY --gx80-plain <GX80 明文目录> --out out/gx9_port

# 2) 看映射表：high 必须 100%，REFUSE/medium 逐条人工补证据
column -t -s $'\t' out/gx9_port/gx9_addrmap.tsv | grep -v high | head -50

# 3) 构建（有非 high 行会直接拒绝）
bash port/gx9/build-gx9.sh --map out/gx9_port/gx9_addrmap.tsv --sdk out/gx9_port/sdk/gx9.h
```

**人工关**（自动化不敢替你做的两件）：
1. **选站点**：`src/fwid.h` 的四字指纹必须从 GX9 明文里**自动挑**并落证据（GX9 只有一份镜像，没有第二版可自证"稳定"）——`port/gx9/README.md` 给了挑选规则。
2. **真机确认**：任何 hook 上机前，先在 NOVA 自己的仿真器里单步（`repo/developer/emu.py` 需要固件工作区）；GX9 的段基址与 GX80 完全不同，`disp/night/hud` 里那些裸 MMIO 地址**一个都不能照搬**。

---

## 7. 已知的坑与未知

| 项 | 状态 |
|---|---|
| GX9 `program` 的 `size` 是装载大小还是压缩后大小 | 已用容器恒等式证明"长度不变、无压缩"（`payload_rel` 累加 == 文件长），但仍需明文复核一次 |
| GX9 的 loader1/2/3 是否与 GX80 同源 | 未知（都加密，无法比较） |
| GX9 的 `focus_selec` 32 MB 段是否常驻 | 未知（TOC 标 `load=0x4500000`，无更多信息） |
| NOVA 的 19 个 hook 在 GX9 是否都有等价点 | 未知（要明文） |
| 上游 installer 引擎 / 签名工具 | **是公开的**（`installer/gx80inst/` 全套 + `installer/project/gx80_sign.py` + 项目签名密钥 + loader JSON）。GX9 只需新写一个 `data/targets.json` 目标条目，不需要重造安装链 |
| GX9 原生已有 Cinelike D/V（V1.1 起） | 官方更新说明；NOVA 的这部分功能在 GX9 上属于冗余，可砍（省 1/3 工作量） |

---

## 8. 文件索引

```
nova-gx9/
  CURRENT.md                    状态板（开工先读）
  _todo.json                    台账（12 条，open=0 收工）
  fw/                           GX9 V15 / GX80 V13 / GX8 V22 官方包 + 解包脚本
  kit/                          upd.py aes5.py gx9info.py mapgen.py gensdk.py memplan.py
  port/gx9/                     pipeline.py build-gx9.sh README.md
  tests/                        test_upd / test_aes5 / test_gensdk / test_memplan / test_mapgen / run_checks
  reports/
    GX9-PORT-REPORT.md          ← 本文
    upd-format.md               容器规格（逐字段偏移 + 三机型对照）
    nova-port-spec.md           上游施工图（917 地址 / 19 hook / 68 站点）
    gx9-memory-map.md           GX9 内存图 + 为什么原地址不能用 + 候选区间
    gx9-key-runbook.md          **取 key 手册**（20 分钟）
    key-candidate-search.md     175 个候选 / 362 次试验的排除记录
    mapgen-validation.md        映射器在 GM1↔GM5 上的精度实测
    toolchain.md                构建环境（含上游 -O3 越界的归因）
```

外部来源：Panasonic GX9 固件页、`flickering-star/lumix-firmware-research`、`gavenomix/lumix-gx8-usb-service`、`iampaulc/open-camera-firmware`（逐条 URL 见 `reports/upd-format.md` 与 `reports/gx9-key-runbook.md` §8）。
