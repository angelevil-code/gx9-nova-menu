# GitHub 情报侦察（穷尽式）—— fork / 新仓库 / 代码搜索

> 取件 2026-12-06 · 无 token · 串行取数 · 原始 JSON 在 `info/github/_api/`，台账在 `info/SOURCES-GITHUB.md`。
> 铁律：别人的说法不当事实；与我们实测冲突的，以实测为准并在 §4 写明冲突。

## §0 一句话结论 + 计数

**GX9 的实现仍然只有我们一家。** 全网 9 个 nova fork 里唯一做 GX9 的 `hoangphi01/GX9-nova`
停在 Phase 0，**卡在我们已经解决的那把 key 上**；13 个搜索查询 296 个仓库里，
**没有任何第三方仓库含有 GX9 的机器码、地址常量或密钥值**。真正值钱的是三份"别人的方法"：
G97 的 USB 协议全表、gen1-key-guide 的密钥表结构、G9 的验签恢复流程。

| 项 | 数 |
|---|---|
| 仓库搜索查询 | 13 |
| 去重后的仓库总数 | **296**（搜索结果 + 9 个 fork 成员 + 1 个手工补扫）→ `info/github/repos-scanned.tsv` |
| fork 网络成员（全量枚举） | **9**（与 `frxncyyy/nova` 的 `forks_count=9` 一致） |
| 下载并逐文件比对的 tarball | **30** 份 / 71.5 MB |
| 判定为"相机固件研究、60 天内活跃、有实质内容" | **20** 个 |
| 其中**上一轮没扫到、本轮新发现** | **13** 个 |

**上一轮漏掉的 13 个**（按重要性）：
1. `hoangphi01/GX9-nova`（GX9 移植 fork，12-05）
2. `HNGSeries/lumix-g97-reverse`（GX9 USB 协议，11-18）——**它不在任何搜索结果里**，是从 GX9-nova 文档里反查出来的
3. `qh7574/lumix-gen1-fw-key-guide`（密钥表结构，11-30）
4. `flwrgirl/lumix-g9-firmware`（G9 全解 + 验签恢复，11-11）
5. `HBHManagement/lumix-g81-recording-limit-hack`（G81 的 29:59 移除，12-03）
6. `kadalluttu/lumix-g95-firmware`（G95 同代容器，11-29）
7. `EDTmagiclab/nova-zh-cn` + `zzwu29/nova-zh-cn`（中文版 fork，12-05）
8. `gavenomix/lumix-gx8-usb-service`（GX8 取 key + 触摸屏 keep-alive，11-16；上一轮只记了 emulator）
9. `ShaoCI-Hz/lumix-fullframe-reverse`（24★，58 分区/协议，10-10）
10. `Siegfried82/lumix-s1m2-research`（19★，S1M2 全逆向，10-09）
11. `Abiiscoding/gh5-firmware`（GH5 UPD + EEPROM 三区，11-16）
12. `d3n3m4/yipeng-gh5s`（GH5S，浏览器装机 + RAM 常驻，11-24）
13. `iampaulc` 的 42 个逐机型工具仓库（11-30~12-01，**没有 GX9**）

---

## §1 fork 扫描结论

### 1.1 方法：不信 `pushed_at`，比树

建 fork 这个动作本身就会把 `pushed_at` 刷成建仓时间。6 个"pushed=12-06/12-05"的 fork
**其实一提交都没有**。所以全部改用 tarball 逐文件 SHA-256 比对（`info/github/_scripts/treediff.py`）。
上游 `main@2026-12-02` 的 tarball sha256 前缀 `674147aeb1d75b40`，与本地 `repo/` 快照
**388 个文件 0 处差异**（只有 2 个我方本地生成的 `.pyc`）——这也再次确认上游 HEAD 没动。

| 仓库 | 树差异 | 实质 |
|---|---|---|
| `hoangphi01/GX9-nova` | +8 / ~2 | **唯一 GX9 移植尝试** |
| `EDTmagiclab/nova-zh-cn` | +26 / ~22 | 中文版（i18n 框架） |
| `zzwu29/nova-zh-cn` | +26 / ~22 | 中文版的再 fork，树与上一行**逐字节相同** |
| 其余 6 个 | 0 / 0 | 空 fork，tarball 与上游**字节相同** |

### 1.2 `hoangphi01/GX9-nova`：同题同目标，但落后我们一整代

它 12-05 建仓、当天推完、之后无提交。新增文件只有 8 个：`STATUS.md`、`LESSONS.md`、
`developer/docs/GX9-PORT.md`、`GX9-RE-CHECKLIST.md`、`developer/sdk/gx9.h`、
`developer/tools/gx9/{README,gx9_updinfo.py,gx9_findkey.py}`。

它自己的状态表：

> **Blocked on** — The GX9 AES-5 key value... **no one has published the 16 bytes**.
> Still needs a GX9 body over USB service mode, or someone's dump.

**而这把 key 已经在我们手里**（`secrets/gx9_key.hex`，`sha256(key)=527bb069f7940900…c331ac9b`
与它引用的指纹逐位相同），`out/gx9_dec/` 36 节已全量解出。它 Phase 0 的四件事
（UPD 解析、key 定位、SDK 骨架、RE 清单）我们都在 12-05～12-06 做完并且走得更远
（映射 347/917、SDK 43/43、NOVA 树 0 error）。**结论：这个 fork 没有可合并的代码，
只有可对照的事实表**，而且它的地址模型有一处硬错（§4.1）。

**最值得马上看的 3 个（fork 侧）**

1. **`GX9-nova/developer/docs/GX9-PORT.md`** —— 它的 36 节组件表（dest/size/enc）与我们的
   `reports/gx9_toc.json` **逐项吻合**（program 9,895,936；postboot1 4,456,448；
   postboot2 7,602,176；osdover 8,781,824；osddata 9,699,328；focus_selec 33,554,432）。
   等于第三方独立复核了我们的容器解析。它的 `GX9-RE-CHECKLIST.md` 是一份很好的**覆盖率清单**，
   可以直接拿来对我们的 917 条地址做交叉核对（它列了 7 组：kernel API / loader / hook / RAM map /
   natmenu / install / fw fingerprint）。
2. **`GX9-nova/STATUS.md` + `LESSONS.md`** —— `LESSONS.md` 里有两条正撞我们的经验：
   "GX80 的 key 在 GX9 上失效（per-model）"、"`port13` 是重定位工具不是移植工具"。
   它另外记了一条我们没写的坑：调 `pcsx` 之外还记了 `f-string` 里反斜杠在 Python<3.12 报错。
3. **`EDTmagiclab/nova-zh-cn/developer/cn/`** —— 唯一一份现成的 NOVA 中文化实现：
   52 KB `lang/zh.txt`、两套 267 KB 子集化 Dream Han Sans、`tools/subset_font.py`（字体子集化）、
   `tools/zh_verify.py`（中文渲染验证）、`src/cn.c` + `cn_hooks.c`（16.7 KB）、
   `installer/gx80inst/i18n.py`。如果我们后面要做中文界面，**不用重造**。

### 1.3 四个指定检查项，逐项结论

| 检查项 | 结论 | 证据 |
|---|---|---|
| 有没有新增机型条目 | **没有**。`installer/data/targets.json` 在 9 个 fork 里机型集合完全相同（14 条：GX80/GX85/GX7MK2 + 区域码）；**GX9-nova 连这个文件都没动** | `gx9-fork` 与 upstream 该文件逐字节相同；zh 版改了 +977 B 但机型集合不变 |
| `fwid.h` 是否多了指纹站点 | **没有**。10 棵树（上游 + 9 fork）的 `developer/src/fwid.h` **全部逐字节相同**（2,368 B，4 个 BL 站点） | `cmp` 全量比对，10/10 IDENTICAL |
| `port/`、`map/` 是否新增 | **上游根本没有这两个顶层目录**（只有 `app/ developer/ docs/ installer/ site/ tools/ webcam`）；`port13` 在 `developer/tools/port13/`。`map/` 只出现在 `fwid.h` 注释引用的 `map/port-v13-feasibility.md`，**该文件不在仓库里**（悬空引用） | `ls -d */` + `find -iname 'map'` 空 |
| `installer/targets.json` 新机型条目 | 同第 1 行：**无** | 同上 |

> 附带一条对我们有用的小发现：上游 `fwid.h` 注释里引用的 `map/port-v13-feasibility.md`（v1.2→v1.3 可行性分析）
> **没有随仓库发布**，所以"上游为什么判定 GX9 不可 port"这类推理链在公开面上是断的 —— 我们不必去找，找不到是正常的。

---

## §2 新仓库

### 2.1 格局：三个赛道上都有人，但没有人在 GX9 上

| 赛道 | 谁 | 到哪了 | 对我们是 |
|---|---|---|---|
| GX80/GX85 本体 mod | `frxncyyy/nova` + 9 fork | v1.0.0，GX80/85/GX7MK2 | 上游 |
| **GX9** | **`hoangphi01/GX9-nova`（唯一）** | Phase 0，卡 key | 落后我们 |
| 同代 mft（G9/G95/G81/GH5/GX8） | flwrgirl / kadalluttu / HBHManagement / Abiiscoding / gavenomix | 全解 + 验签 + 部分 RAM unlock | **方法库** |
| 全画幅（S1/S5/S9/S1R2） | ShaoCI-Hz、Siegfried82、LoredCast、d3n3m4、zhy-666-6 | 容器/协议/开机链 | 参考 |

值得注意的两个**趋势信号**：

- `iampaulc` 在 11-30~12-01 之间**批量建了 42 个** `lumix-<机型>-firmware-tools`（GX1/GH1/GH2/GF1-3/
  LX3/LX5/FZ/TZ/FS/FT/FX/FP/FH/VLUX/D-LUX 全系），把"逐机型工具"工业化了 ——
  但**没有 GX80/GX85/GX9/G95**。也就是说：有人有能力、有模板、正在铺机型，**我们这台还没被铺到**。
- nova 建仓至今 **15 天**（11-21 → 12-06）就有 67★ / 9 fork / 14 open issues。
  GX9 的首发窗口是真的在收窄，但对手目前还卡在同一把钥匙上。

### 2.2 最值得马上看的 3 个（新仓库侧）

#### ① `HNGSeries/lumix-g97-reverse`（2026-11-18，2★，Python，32 KB）★★★

**为什么最值**：它把 GX9 的服务 USB 原生协议写成了可直接照抄的表，而且**独立印证了我们用真机代价换来的两条红线**。

`lumix_native.py` 头部（逐字）：

| 项 | 值 |
|---|---|
| 传输 | `04da:2370`，vendor class 0xff，bulk OUT `0x01`/IN `0x82`，int IN `0x83` |
| 关键技巧 | **每个 phase 前都要发 vendor control setup**：`ctrl(0x40,0,0,0)` 在 bulk OUT 前，`ctrl(0x40,0,0,1)` 在**每一次** bulk IN 前 |
| 帧长 | class→len：`{0x08:16, 0x01:1030, 0x02:32774, 0x03:8198, 0x04:4102, 0x05:106, 0x10:262}` |
| 校验 | `[L-2] = sum(frame[1:L-2]) & 0xff`，`[L-1]=00` |
| 读 | `0x5c` 1 KiB 块（`[4:8]`=start，`[8:12]`=start+1024，回复 class1 op `0x05`，数据在 +4）；`0x9b` 绝对 2 字节；`0x75` RAM 相对字读（`addr = 0x80000000 + 2*index`）；`0x35` 设置区索引读 |
| 写 | `0x9c` 绝对 2 字节写，ACK `0800ff01…` |
| 安全 | **"addresses 0x40000000 and op 0x70 froze the GX9 (needed physical power cycle)"** |

最后一条与我们 `CURRENT.md` §五的红线**完全一致**（`0x70` 与 `0x40000000` 永久禁用），
但我们是从事故里学来的，它是从 GX9 笔记里抄的 —— 两条独立来源互证，这条红线可以定性为**硬的**。

**怎么用**：① 我们 `port/gx9/usb_read.py` 的帧格式/校验可以与它逐条对齐（尤其 `0x75`/`0x35` 两个我们没用的 opcode）；
② 它 README 写"dispatcher 每次会话约 **40–46 次读**后就死，只能拔电池"，而我们两轮真机共 **37 次块读**——
如果这条成立，就能解释我们为什么总觉得读得太少（见 §4.4，目前是**假设不是事实**）；
③ 它给的 `lumix_drain_test.py`（每轮读后**同时抽干中断端点**）值得抄进我们的读循环。

#### ② `qh7574/lumix-gen1-fw-key-guide`（2026-11-30，0★，11 KB）★★★
**唯一一份把"密钥在哪、怎么证明拿对了"写成判据的文档。**

它的核心结构描述：密钥是 **RTOS 主程序数据段里的一张表**，位于 program 镜像的 ~88–90% 处（我们 1.5.1 实测在 **93.4%**，比它说的更靠后）：
`[u32 1][u32 0][16 B main][16 B attachment][ASCII lens anchors]`，并给了六条验收判据
（明文 SHA-256 逐节命中、重加密能字节复现、`hsqs`/`0x016F2818`/ARM 向量序言单块命中……）。

**我按这个结构在我们自己的明文里离线验了一遍，成立**（这是本轮唯一的"新实测"）：

| 项 | 实测（`out/gx9_dec/03_program.bin`，1.5.1） |
|---|---|
| 表头 `01 00 00 00 00 00 00 00` | `0x8d02bc`，全镜像**唯一** |
| 16 B key | `0x8d02c4`，全 36 节**唯一**出现（命中 1 次） |
| 紧随其后的 ASCII anchor | `0x8d02d4` 起 `WZdHYAXg…`（64 B），全镜像**唯一** |
| lfr 公布的 1.4 偏移 `0x8d0284` | 在 1.5.1 里**全零** → 版本差 **+0x40** |

**怎么用**：把"按固定偏移取 key"换成"按 **anchor/表头 pattern** 取 key"，得到一把**版本无关的定位器**：
扫 RAM（或扫任意 fw 版本明文）找 `01 00 00 00 00 00 00 00` + `WZdHYAXg`，命中即 key 前 16 B。
这比记 `0x8d0284`/`0x8d02c4` 稳得多，也顺手解释了为什么我们的 `gx9-key-runbook.md` 写的 `+0x284`
仍然取到了 key —— 我们下游解析器是**按指纹搜**的，不是按偏移（见 §4.2）。

#### ③ `flwrgirl/lumix-g9-firmware`（2026-11-11，11★，Python，126 KB）★★☆
**同代机型里装机链做得最完整的一份。**

- G9 (MC471) fw2.7，**49 个组件全部解出**并与目录 SHA-256 全量吻合；
- **未改动的官方包可以字节级重建**（rebuild byte-for-byte）——这是我们 installer 移植最需要的性质；
- **恢复了 G9 的 ECDSA verifier**，并说它"在 emulation 里通过"（`docs/authentication.md`：
  64 B 字段 @`0x220` 是 ECDSA P-256，profile 是 `ecdsa-p256` + `panasonic`）；
- 用 Unicorn/QEMU 跑**原厂文字光栅器**，并和 QEMU 原生图形控制台逐像素比对。

**怎么用**：我们的 `installer` 移植（`port/gx9/targets_gx9.json` 六类 action、35/35 校验、17 条未验证）
最缺的就是"整包重建 + 验签自证"这一段，它的 `docs/building.md` / `docs/authentication.md` 是现成路线。
另外它明确说 **menu/input 还没 boot 起来** —— 说明"跑通原厂光栅器"不等于"跑通 UI"，别被标题误导。

**次优（没进前三，但别丢）**：
- `HBHManagement/lumix-g81-recording-limit-hack`：G81(MC361) 把 **29:59 → 99:59**，正是 NOVA 的视频特性；
  它先真机验"限制是时间不是容量（停在 1799 s）"再去找地址 —— **"先用行为把搜索目标钉死，再去扫常量"**
  这个方法论值得抄进我们的 4K/录制限制工作。它还留了 `docs/SAFE-FLASH-PROTOCOL.md`。
- `kadalluttu/lumix-g95-firmware`：G95/G90/G91 **三个型号共用同一份字节相同的固件**（我们 GX9 没有这个问题，但可对照）；
  38 节、ThreadX+Linux+APU+`focus_selec` 33.5 MB —— 形态与 GX9 最接近的一台，它的 `docs/key-recovery.md` 可当第二意见。
- `gavenomix/lumix-gx8-usb-service`：**触摸屏 keep-alive**（~2 分钟点一次屏，否则 ~4 分钟无操作自动关机），
  以及 `--dump --pace 15` 的节奏参数。我们下一次真机会话应该直接照这个做（见 §4.4）。

---

## §3 代码搜索

### 3.1 先说失败：GitHub code search 无认证不可用

```
GET https://api.github.com/search/code?q=0x03E80000  ->  HTTP 401 {"message":"Requires authentication"}
```

试了 5 个查询（`0x03E80000`、`GX9+lumix`、`MC282`、`fwid.h`、`nova+installer+targets`），**全部 401**。
环境里没有 `GITHUB_TOKEN`、没有 `gh` CLI、没有 `~/.git-credentials`。原始报文留档：
`info/github/_api/code_0x03E80000.json` 等 5 份。

换了两个公开替代也都不通：`grep.app` 返回 Vercel Security Checkpoint；`sourcegraph.com` 返回 Firewall Block。

### 3.2 替代方案：把 30 份 tarball 全下载，本地 grep 全树

这比 code search 更强 —— code search 只索引默认分支的文本，我们连**二进制/未索引**的文件都能扫，
而且结果可复跑：

```bash
cd nova-gx9/info/github
grep -rIl -a -F '0x03E80000' .   # 以及 MC282 / 8d0284 / 527bb069 / fwid.h / targets.json / GX9
```

| 命中模式 | 结果 |
|---|---|
| `0x03E80000`（我们实测的 program 链接基址） | **0 命中**（29 份第三方树里一次都没有） |
| `MC282`（GX9 机型码） | **0 命中**（nova 树里只有 `installer/tests/test_core.py:223` 拿它当"不支持的机型"反例） |
| `527bb069…`（key 指纹） | 只出现在 `GX9-nova` 的文档里，**没有任何一处是 key 值** |
| `0x8d0284`（lfr 的 1.4 key 偏移） | 只出现在 `HNGSeries/lumix-g97-reverse`（6 个文件）与 `kadalluttu/lumix-g95-firmware` |
| `DC-GX9` | 只在 nova 全家的 `test_core.py`（同上，反例） |
| `GX9` | 只有 nova 全家 + G97 文档 |
| `fwid.h` / `targets.json` | 只有 nova 全家（== 我们自己的上游） |

**结论（本轮最硬的阴性证据）**：截至 2026-12-06，**没有任何公开仓库包含 GX9 的地址常量、
机器码、`fwid.h` 指纹站点或 key 值**；提到 GX9 的地方全部是 nova fork 的文档或"不支持的机型"测试用例。
GX9 的机器可读实现**全世界目前只有 `out/gx9_port/` 这一份**。

### 3.3 最值得马上看的 3 个（代码搜索侧）

1. **`HNGSeries/lumix-g97-reverse/lumix_native.py`（协议实现，可直接对拍）**
   → 与 `port/gx9/usb_read.py` 逐条比：帧长表、`sum(frame[1:L-2])&0xff`、每个 phase 前的 `ctrl(0x40,0,0,{0,1})`、
   `0x9b` 回复 op `0x36` 数据在 `[4:6]`。**特别是 `0x75`（RAM 相对字读）和 `0x35`（设置区索引读）这两个我们没用过的 opcode** ——
   `0x75` 用 `addr = 0x80000000 + 2*index`，理论上能一次拿到 RAM 里任意字，比按绝对地址读更"合法"。
2. **`qh7574/lumix-gen1-fw-key-guide` 的"数据段密钥表" + 六条判据**（已在本轮离线验证，见 §2.2②）
   → 建议把它沉淀成 `port/gx9/key_from_block.py` 的 pattern 模式（`--anchor WZdHYAXg`）。
3. **`GX9-nova/developer/tools/gx9/gx9_findkey.py` 的 oracle 实现**
   → 它用"逐组件解密 + 比对 `record+0x1C` 明文哈希"当 oracle；我们 `port/gx9/key_from_block.py` / `fw/key_candidates.py`
   是同一思路。可拿它的实现当**独立第二实现**，验证我们的 17 条不变量不是自证自洽。

---

## §4 与我们实测冲突 / 需要纠正的地方（以实测为准）

### 4.1 地址模型：`linked = file_offset + 0x80000` 是错的（差 0x3E00000）

`GX9-PORT.md` 写：

> So the linked-address base is `0x80000` and the file→linked mapping is `linked = file_offset_within_program + 0x80000`.

`load_addr = 0x80000` 这个**字段值我们实测一致**（`reports/gx9_toc.json` → `sections[3].load_addr = 524288`），
但把它当**代码链接基址**是错的。拿它算一下就知道：我们 SDK 的 `fs_open` GX9 地址是 `0x4209a2c`，
按它减 `0x80000` 得 `0x419a2eb` ≈ 68.9 MB，**远超 program 的 9,895,936 B**，直接越界。

实测的正确基址是 **`0x3E80000`**（= 运行时 RAM `0x83E80000` − `0x80000000`）。抽样 6 个 SDK 入口验证：

| 入口 | GX9 地址 | −0x3E80000 | 首 4 字节 | 判定 |
|---|---|---|---|---|
| `fs_open` | `0x4209a2c` | `0x389a2c` | `2de9f047` | `push.w {r4-r7,r10,lr}` ✓ |
| `fs_read` | `0x4209bea` | `0x389bea` | `1fb50379` | `push {r0-r4,lr}` ✓ |
| `fs_write` | `0x4209c28` | `0x389c28` | `1fb50379` | ✓ |
| `fs_close` | `0x4209bdc` | `0x389bdc` | `10b50179` | `push {r4,lr}` ✓ |
| `os_sleep_ms` | `0x41b2f34` | `0x332f34` | `2de9f041` | ✓ |
| `indicator_set` | `0x412c6de` | `0x2ac6de` | `f8b50746` | ✓ |

6/6 命中合法 Thumb-2 序言。**结论：`0x80000` 是 UPD 的 dest 字段，不是链接基址；对方若按自己的公式去 patch，
每一个地址都会偏 `0x3E00000`。** 它 `gx9.h` 里把 `GX9_PROGRAM_DEST 0x00080000` 和
`GX9_PROGRAM_RAM 0x83e80000` 并列写，等于自己已经拿到了正确值，只是把两者混用成了同一个东西。

### 4.2 key 的镜像偏移：`0x8d0284` 是 1.4 的；1.5.1 实测 `0x8d02c4`

lfr / GX9-nova / 我们自己的 `gx9-key-runbook.md`（第 19、52–53 行）都写 `0x8d0284` / RAM `0x84750284`。
在本机 1.5.1 明文里，`0x8d0284` 起 16 B **全零**；真正的 key 在 **`0x8d02c4`**，差 `+0x40`。

- 这不是冲突而是**版本差**（GX9-nova 也提示了 "ours is 1.5.1, so version-shifted"），但**我们自己的 runbook 数字该更新**；
- 当时仍取到了 key，是因为下游 `key_from_block.py` **按指纹搜整块**，不按偏移 —— 侥幸但正确；
- 建议把 runbook 的定位方式改成 pattern（§2.2②），把它写成"1.4 = 0x8d0284，1.5.1 = 0x8d02c4，通用 = 扫 anchor"。

### 4.3 "GX9 key 拿不到、永远阻塞" → 对我们**不成立**

GX9-nova 的 `STATUS.md` 把 "the 16 bytes are not published" 当成死锁。事实：
**key 已在本机**，`sha256(key) = 527bb069…c331ac9b` 与它引用的指纹逐位相同，
`out/gx9_dec/` 36 文件共 102,534,144 B = TOC 的 `payload_bytes`，且 27 个加密节全部解出、
17/17 容器不变量通过。**对方的阻塞点 = 我们的已完成项。** 反过来说：如果以后要公开讨论，
"我们有这把 key"本身就是一条不应外泄的信息（`secrets/` 不外传的规矩继续有效）。

### 4.4 会话读次数上限：`~40–46 次` 是**未验证假设**，不是事实

G97 README 说 GX9 的 dispatcher 每次会话约 **40–46 次读**后就死、只能拔电池。
我们两轮真机共 **37 个块**（`out/ram_reads/` 37 个文件），**没有记录到硬上限**
（我们的报告里没有"读满就死"的观察，只有 `0x70` / `0x40000000` 两次冻结）。

所以：**不能当事实用**。但两条旁证值得下一次真机时验证：
① G97 说 40–46 次；② GX8 说"~4 分钟无操作自动关机，每 2 分钟点一次触摸屏可保活"。
如果 ① 成立，"把 37 次读到 45 次"和"提前规划读哪一块"比"加批量"更值钱；
如果 ② 成立，我们的会话是被**自动关机**掐断的，不是被 dispatcher 掐断的 —— 这两者的对策完全不同。
**建议下一轮真机第一个实验：不做任何有用的事，只连续读同一块并计数 + 同时点屏，把上限和死因钉死。**

### 4.5 service 模式进入组合：两套说法，我们的是实测

| 来源 | 组合 | 结果 |
|---|---|---|
| 我们 `reports/hardware-runbook.md` | `播放 + AF/AE LOCK + →` 开机 | **实测可读 RAM**（37 块） |
| `HNGSeries/lumix-g97-reverse` | 解密要 `P` + 按住 `DISP + AF/AE LOCK`；而 `Playback+AF/AE LOCK` 那条只开 **CAMERA INFO**，"info-only and exposes NO USB" | G97 机型 |
| 上游 NOVA `docs/region-unlock.md` | `P` + `PLAYBACK + AF/AE LOCK + RIGHT` | 上游文档 |

我们的组合与上游一致且**有真机读数作证**，所以对 GX9 **以我们为准**。
但 G97 的说法提示一件事：GX9 上可能**同时存在**两个相邻模式（info-only / 可 USB），
如果哪天我们的组合失灵，**下一个要试的就是 `DISP + AF/AE LOCK`**。这条值得写进 runbook 的"失败回退"。

### 4.6 "密钥融合在芯片里" vs "密钥在主程序数据段"

`Abiiscoding/gh5-firmware` 的结论是 "decryption needs a key fused into the camera's chip (not in the file)"。
我们和 gen1-key-guide 的实测都指向另一边：**key 在 RTOS 主程序的数据段里，随明文 program 一起进 RAM**
（我们在 `0x8d02c4` 物理看到了它）。两者不矛盾 —— "不在文件里"对，"在硅里"错；
但这个措辞差异会让后来者以为**离线无解**，从而放弃。**引用 GH5 那份时要标注这处措辞冲突。**

### 4.7 `0x9b @0x80208000 → fe2b`：未复现（不是否定）

G97 与 GX9-nova 都说这是 GX9 的"握手探针"，值 `fe2b`。我们的 `out/ram_reads/` **没有 `0x80208000` 这一块**
（我们的读都在 `0x03xxxxxx` / `0x05xxxxxx` 两个带），所以**无法证真也无法证伪**。
下次真机值得读一发（单次 2 字节，风险最低），成功就等于白得一个"链路活着"的判据。

---

## §5 我们能立刻拿的三样东西（按性价比）

1. **把 `0x75`（RAM 相对字读）加进 `port/gx9/usb_read.py`**
   依据：`HNGSeries/lumix-g97-reverse/lumix_native.py` 的 opcode 表。它比 `0x5c`（1 KiB/次）省 512 倍带宽，
   比 `0x9b` 更"合法"（不需绝对地址）。风险：新 opcode 在 1.5 固件上可能不应答 → 单发、失败即退。
2. **key 定位器改成 pattern，并顺手把 runbook 的 `+0x284` 更正为 `+0x2C4`**
   依据：§2.2② 的离线实测（表头 `0x8d02bc`、key `0x8d02c4`、anchor `WZdHYAXg` @`0x8d02d4`，三者全镜像唯一）。
   收益：任何 fw 版本都能定位；也把"我们为什么取到了 key"写成可复现的理由，而不是"照手册恰好对"。
3. **下一次真机的第一个实验改成"测会话上限 + keep-alive"**
   依据：G97（40–46 次）与 GX8（触摸屏保活）两条互相独立的旁证。
   ｜做法：连续读同一块并计数，同时每 2 分钟点一次触摸屏，记录"第几次失败 / 是否伴随自动关机"。
   这一条能把 `_todo.json` 里 `T17`（token 批量化）和 `T55`（新读命令真机验证）的**前提数据**先钉死。

---

## §6 没拿到 / 仍未知

1. **GX9 的 fw 1.4 镜像**（`GX9__V14.bin`）：GX9-nova 引用 sha256 `e26e4b42…` 与 TousLesDrivers 镜像，
   我们没取，所以"**1.4 与 1.5 只差 8 个组件**"这条**无法复核**（对方说法）。
   如果能拿到，就能解释 §4.2 的偏移差、并且多一份"同机型不同版本"的重定位样本。
2. **`out/gx9_dec/03_program.bin` 里 `0x8d02c4` 配套的 16 B "attachment" 槽位**：在 1.5.1 里被 64 B ASCII
   anchor（`WZdHYAXg…`）占据，没有第二个二进制 key。是不是别的机型才有双 key，未知。
3. **`0x83f1801a`（policy 旁路标志）**：三方都提，我们**没有真机验证过读写**。属于"高风险、未验证"。
4. **`HNGSeries/lumix-g97-reverse` 的 opcode 表是 G97 上验证的**，其中 `0x75`/`0x35` 在 GX9 上未验证（同 §4.7）。
5. **`d3n3m4/yipeng-gh5s` 与 `iampaulc` 的 42 个工具仓库都没下 tarball**（58 MB / 32 MB 级），
   只读了 README/元数据；如果后面需要"浏览器装机"的现成实现，再单独取 `yipeng-gh5s`。
