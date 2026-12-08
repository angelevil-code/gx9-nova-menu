# 平行工作比对：`hoangphi01/GX9-nova`（同目标 fork）＋ `HNGSeries/lumix-g97-reverse`（同代逆向）

> 写于 2026-12-06 11:15｜作者 `intel-mine`｜**只读**分析了两个外部仓库，本文件是唯一新增产物（另把 G97 tarball 解到 `info/github/HNGSeries__lumix-g97-reverse/tree/`）。
> 纪律：他们的说法不当事实用；凡与本机实测冲突，以实测为准并给出复跑命令。
> **本文件不含 `secrets/gx9_key.hex` 的内容**，只引用公开指纹 `sha256(key)=527bb069…31ac9b`。

---

## 0. 一页纸（给 lead 直接引用）

| 问题 | 答案 |
|---|---|
| 他们 `program` 的 `dest 0x00080000` 与我们的 linked base `0x03E80000` 一致吗？ | **不是一回事**。`0x80000` 是容器目录里的 `load` 字段（槽位图），**GX80/GX9/G97 三台机都是 `0x80000`**，而三台的代码链接基址分别是 `0x20000` / `0x03E80000` / 未知 → 该字段不可能是链接基址。他们「`linked = 文件偏移 + 0x80000`」这条换算**整体偏低 `0x3E00000`**。 |
| 他们的「运行镜像在 service `0x83e80000`」与我们的 `0x03E80000` 一致吗？ | **一致**，差常数 `0x80000000`（service 别名）。他们自己文档里就能自证：`0x83e80000 + 0x970000 = 0x847f0000` = 他们写的 postboot1 起点；我们这边 `0x03E80000 + 0x970000 = 0x047F0000` = 我们的 postboot1 运行时基址。 |
| 一句话结论 | **§2.1 容器/段表/密码 14 条、§2.4–2.7 起点/策略/key/USB 17 条，逐项 ✅ 或已解释的 ⚠️；1 项硬冲突（基址换算，§2.2）；1 项未验（1.4↔1.5 只差 8 组件）；另有 1 项他们"顺手写错"的 GX80 事实（把链接基址 `0x20000` 当成容器字段值）。** |
| 他们工具最值钱 | ① `gx9_findkey.py --fingerprint`：**不依赖偏移**的全域指纹找 key（换机型/换版本唯一可靠的办法）；②「`eep_ow_a`/`eep_ow_b` 共享明文哈希但 IV 不同」当**解密链路自检**。 |
| 他们工具最要命 | `--oracle` 默认对整镜像逐 4 字节窗口解密一整节（`dram_sleep` 6 KiB）→ 9.4 MB 镜像约 250 万次候选，纯 Python 要**数小时**（我们 numpy 路径也要 ~25 分钟）；而指纹模式 9.4 MB 只要 **1.92 s**（实测）。 |
| G97 仓库最值得看 | ① **dispatcher 寿命实测**（~40–75 条命令就死、`dev.reset()` 救不回、中断端点反而更糟）；② **跨机型不变量**（`0x9b @0x80208000 → fe2b` 与 GX9 完全相同；`program` 槽 `0x83e80000`/`0x970000` 也相同）。 |
| 附带发现（G97 的缺陷，可公开反馈） | 他们的 partition 清单把容器 `load` 字段当**文件偏移**（`program` 的 `file_offset` 写成 `0x80200`），因此 `lumix_decrypt.py --find-key` 的 oracle 取的是**错误密文**，**即使 key 对了也永远不会命中**。 |
| 我们要不要互通 | **单向给结论（不含 key/明文），不索取、不联合开发。** 可发的 4 条全是容器元数据/算术，见 §6。 |

---

## 1. 材料与方法

### 1.1 读了什么

| 来源 | 路径 | 规模 | 读法 |
|---|---|---|---|
| fork 1/6 | `nova-work/gx9-nova/GX9-nova-main/STATUS.md` | 4.2 KB | 全文 |
| fork 2/6 | `nova-work/gx9-nova/GX9-nova-main/LESSONS.md` | 4.1 KB | 全文 |
| fork 3/6 | `nova-work/gx9-nova/GX9-nova-main/developer/docs/GX9-PORT.md` | — | 全文（含 36 组件表） |
| fork 4/6 | `nova-work/gx9-nova/GX9-nova-main/developer/docs/GX9-RE-CHECKLIST.md` | — | 全文 |
| fork 5/6 | `nova-work/gx9-nova/GX9-nova-main/developer/sdk/gx9.h` | — | 全文 |
| fork 6/6 | `nova-work/gx9-nova/GX9-nova-main/developer/tools/gx9/gx9_findkey.py`、`gx9_updinfo.py`（+ 同目录 README） | 3.9 / 2.2 KB | 逐行 |
| G97 | `info/github/HNGSeries__lumix-g97-reverse/tree/`（`README.md`、`pana_unpack.py`、`lumix_decrypt.py`、`lumix_native.py`、`g97_v13_partitions.json`；同目录留 `HNGSeries__lumix-g97-reverse.tar.gz` 原名快照） | 28 KB tarball / 15 文件 | 全文 + 清单逐条 |

> 许可：fork 沿用上游 `frxncyyy/nova` 的 **MIT + Commons Clause**（与我们 `repo/LICENSE` 同）；G97 仓库是 **MIT**（© 2026 HNGSeries）。两者都只读引用，未复制代码；G97 的写法只作参考（见 §4.2 G3、§5 A3）。

交叉阅读的本项目产物（只读）：`CURRENT.md`、`reports/upd-format.md`、`reports/gx9-memory-map.md`、`reports/gx9-mapping-status.md`、`reports/postboot-match.md`、`reports/info-scout.md`、`reports/lfr-gx9-mining.md`、`reports/key-candidate-search.md`、`reports/INDEX.md` §10、`kit/upd.py`、`kit/aes5.py`、`kit/gx9info.py`、`port/gx9/usb_read.py`、`port/gx9/key_from_block.py`、`reports/parallel-gx9-nova.md`（同族早前一份）。

### 1.2 关键复跑命令（全部只读，约 30 秒）

```bash
cd nova-gx9
# ① 三台机的容器 load 字段（他们冲突的源头）
python - <<'PY'
import zipfile, struct
def dump(path, data):
    n=struct.unpack_from('<I',data,0x2E8)[0]
    for i in range(n):
        at=0x2EC+i*0x5C
        name,rel,size,load,flags,sha,iv,_=struct.unpack_from('<12s4I32s16s16s',data,at)
        nm=name.split(b'\0')[0].decode()
        if nm in ('program','postboot1','postboot2'): print(path,nm,hex(load),hex(size))
dump('GX9__V15', open('fw/GX9__V15.bin','rb').read())
dump('GX80__V13', zipfile.ZipFile('fw/GX80_V13.zip').read('GX80_V13.bin'))
PY
# ② 链接基址 4 地址唯一命中 + program 末 == postboot1 起 + 策略半字 + key 槽为 0
python - <<'PY'
d=open('out/gx9_dec/03_program.bin','rb').read()
for a in (0x0409a0a5,0x03fef621,0x04098137,0x0402b82a):
    off=a-0x03E80000; print(hex(a),hex(off),d[off:off+8].hex(),d.count(d[off:off+8]))
print('program_end',hex(0x03E80000+len(d)),'pb1',hex(0x047F0000))
print('policy@0x9801a',d[0x9801a:0x9801c].hex(),'keyslot_zero',set(d[0x8d0284:0x8d0294])=={0})
PY
# ③ 他们给 eep_ow_a/b 的“共享明文哈希”到底成不成立
python -c "a=open('out/gx9_dec/11_eep_ow_a.bin','rb').read();b=open('out/gx9_dec/12_eep_ow_b.bin','rb').read();print(a==b,len(a))"
# ④ 他们的 UPD 检查器在我们镜像上跑得对不对
python -I nova-work/gx9-nova/GX9-nova-main/developer/tools/gx9/gx9_updinfo.py fw/GX9__V15.bin | head -12
```

期望：① `program` 在 GX9/GX80 上**都是** `0x80000`；② 4 个地址 `count=1`、`program_end=0x47f0000`、`policy=0000`、`keyslot_zero=True`；③ `True 131072`；④ 与 `kit/gx9info.py info` 逐字段相同（MC282 / `0x0151` / CRC `0xaf368de2` / 36 段）。

---

## 2. 事实对照表

图例：**判定** = ✅一致 / ⚠️口径不同但不冲突 / ❌冲突 / ❓未验。
**证据** = [测] 本机实测（给了命令）/ [引] 引用外部 / [推] 推断。

### 2.1 容器、段表、密码（全部 ✅）

| # | 项 | 他们（fork） | 我们（实测） | 判定 | 证据 |
|---|---|---|---|---|---|
| C1 | 魔数/尺寸 | `UPD\0`；body=`len−512` | 同 | ✅ | [测] ② 与 `kit/gx9info.py verify`（17/17） |
| C2 | 型号/版本 | `MC282`；header ver `0x0151`（1.5.1） | 同 | ✅ | [测] ④ |
| C3 | 外层 CRC32 | `0xaf368de2` over `data[512:]` | 同 | ✅ | [测] ④ |
| C4 | 内层重复头/厂商标记 | `@0x2a0 == data[:0x40]`；`panasonic` @0x200 | 同 | ✅ | [测] ④ |
| C5 | 目录 | 36 条 × `0x5c` @`0x2ec`，`<12s4I32s16s16s` | 同（我们的字段名：`payload_rel / size / load_addr / type / sha256 / iv / reserved`） | ✅ | [测] ④ |
| C6 | 明文摘要位置 | `record+0x1C`（32 B，**明文** SHA-256） | 同；9 条 type=2 逐字节验证，35/35 解密节命中 | ✅ | [测] `kit/gx9info.py verify`、`decrypt` |
| C7 | IV 位置 | `record+0x3C`（16 B） | 同（35/35 命中反证 16 B IV 正确） | ✅ | [测] 同上 |
| C8 | 加密标志 | `3`=AES-5-CBC 加密，`2`=明文 | 同（27 加密 / 9 明文） | ✅ | [测] ④ |
| C9 | 密码算法 | 5 轮 AES-128-CBC = NOVA 的 `aes5.py` | 同；且**他们的 `aes5.py` 与上游 NOVA 的逐字节相同** | ✅ | [测] `sha256=7febed6f…` 两个文件相同；我们 `kit/aes5.py` 是另一实现（`b2246ab6…`），同一算法，35/35 自证 |
| C10 | 段大小/起点表 | 36 段全表（dest/size/enc） | 逐条相同（含 `osdover 0x1e00000`、`osddata 0x2660000`、`focus_selec 0x4500000/0x2000000`） | ✅ | [测] ② 与 `reports/gx9_toc.json` |
| C11 | 非空段数 | "35 个非空组件全部解出" | 36 段里 35 个非空（`storage` size=0），35/35 SHA 命中 | ✅ | [测] `gx9info decrypt` |
| C12 | GX9 有第二套 Linux 子系统 | `zimage/rootfs*/apu_*/zboot/dtb`，NOVA 不碰 | 同（我们归 `linux_apu`） | ✅ | [测] `gx9-memory-map.md` §1 |
| C13 | RTOS | ThreadX SMP / Cortex-A7 / RVDS G5.6.1.5.1 | 同（`program+0x8d022c` 字面串命中） | ✅ | [测] `lfr-gx9-mining.md` |
| C14 | 硬编码地址规模 | "~1,700 个"（含 `.inc` 表） | 地址宇宙 **917 个去重地址 + 43 SDK 入口**；我现场在 fork 的 `developer/{src,sdk}` 数到 **2,627 个不同 ≥4 位十六进制字面量**（含非地址常量） | ⚠️ 口径不同，量级一致 | [测] `grep -rhoE '0x[0-9A-Fa-f]{4,8}' … \| sort -u \| wc -l` |
| C15 | UPD 打包/验签机器可复用 | 目录/CRC/摘要/IV/ECDSA P-256 全部照搬，只换型号码+key+补丁偏移 | 同；签名覆盖 `0x2a0` 起 `0x4c+36*0x5c=3388` B、公钥点 `0x04622baa` 我们也落到 1.5 上 | ✅ | [测] `prior-art.md` §2、`lfr-gx9-mining.md` |
| C16 | `port13` 能不能复用 | "**不能**，只是重定位工具" | 数据不能、**方法可用**（fail-closed + 多渠道 + 原字节复核），靠它做到 347/917 | ⚠️ 分歧（方法 vs 数据） | [测] `GX9-PORT-REPORT.md` §3、`batch-match.md` |

### 2.2 ★ `program` 的「加载基址」——唯一硬冲突

他们的原文（两处，互相矛盾）：

* `STATUS.md`「Key facts」：**"GX9 `program` loads at `0x00080000` (GX80: `0x20000`)"**
* `GX9-PORT.md`：**"the linked-address base is `0x80000` and the file→linked mapping is `linked = file_offset_within_program + 0x80000`"**
* `gx9.h`：`GX9_PROGRAM_DEST 0x00080000`、`GX9_PROGRAM_RAM 0x83e80000`、`SIZE 0x970000`
* 同一份 `gx9.h` 注释：**"the running ARM program image sits at service/RAM `0x83e80000 .. 0x847f0000`"**

三个数放在一张表里就露馅了：

| 数 | 是什么 | 谁的 | 证据 |
|---|---|---|---|
| `0x00080000` | 容器目录 `+0x14` 的 `load` 字段 | 他们当成了"链接基址" | [测] GX9 **和 GX80 V1.3 都是 `0x80000`**（见 ②） |
| `0x03E80000` | GX9 代码里真实使用的链接基址 | 我们 | [测] 4 个公开地址各取前 8 B 在 `03_program.bin` 里**唯一命中**，`地址−文件偏移` 全等 `0x3E80000`；另有 `program_end 0x03E80000+0x970000 = 0x047F0000` **正好等于** postboot1 运行时基址（他们自己写的 `0x847f0000 − 0x80000000`） |
| `0x83E80000` | `0x03E80000` 的 service 别名（+`0x80000000`） | 双方都对 | [测] `0x83e80000−0x03e80000=0x80000000`；同一常数在 policy、key、pb1–pb5 上全部成立 |

**结论（两条要分开说）：**

1. **`0x83e80000` 那句与我们一致**（同一布局，只差 `0x80000000` 别名）。他们文档内部也自洽：`0x83e80000+0x970000=0x847f0000`=他们写的 pb1 起点；pb1..pb5 整个列表减去 `0x80000000` 后，与我们 `0x047F0000/0x04C30000/0x05370000/0x05390000/0x053B0000` **五个全中**。
2. **`0x80000` = 链接基址 这句是错的**，且**不是小错**：按他们的换算式，GX9 每个绝对地址会**整体偏低 `0x3E00000`**（≈ 65 MB）。他们现在卡在 key、还没开始做地址，所以尚未造成损失，但一旦开做，这就是"全部地址一起错"的量级。

**为什么可以断定 `load` 字段不是链接基址（三条独立证据，全部只用公开数据/容器元数据）：**

| 证据 | 内容 |
|---|---|
| E1 跨机型同值 | `program` 的 `load`：GX80 V1.3（MC262）= `0x80000`，GX9 V1.5（MC282）= `0x80000`，G97 V1.3（MC3241）= `0x80000`。三台不同年代的机器**同一个值**，而它们的代码基址至少相差 65 MB（GX80 `0x20000` vs GX9 `0x03E80000`）→ 该字段与代码链接无关。 |
| E2 槽位链自洽、但与运行时不连续 | `load` 链在 `postboot1→…→focus_selec` 上严格首尾相接（`pb2 = pb1+size` 等，GX9/GX80/G97 都成立），说明它是**一张固定的槽位/装载图**；但 `program` 与 `postboot1` 之间恒定留 `0x250000`（GX9 与 G97 完全相同），而**运行时**里 `program 末 == postboot1 起`（严丝合缝）→ 两套编号不是同一个空间。 |
| E3 他们的 GX80 旁证是抄来的 | `STATUS.md` 括号里写 "(GX80: `0x20000`)" —— `0x20000` 是 NOVA `sdk/gx80.h` 里的**链接基址**，不是 GX80 容器的 `load` 字段（GX80 容器也是 `0x80000`）。两个不同来源的数被并排放进了一句因果句。 |

**对我们自己的提醒（不冲突，但别被带跑）：** `reports/upd-format.md` §2 表格里写着「`load_addr` … GX9 `0x80000`」并在同页 §4 明确说"该字段不能支持基址说法、真实映射另找证据（T05）"——表述是对的，但**脱离 §4 单看 §2 的表格容易读成"基址 0x80000"**，与 fork 犯的是同一个误读。建议 lead 在 §2 表头加一句"`load_addr` = 槽位图，**不是**链接基址"，否则下一个接手的人还会再踩一次。

### 2.3 三套地址空间（把 fork 的两种数、我们的两种数放进一张图）

```
项                program 内偏移   槽位/装载图 (UPD +0x14)   运行时/链接 (代码字面量)    service (USB 读)
program           —              0x00080000               0x03E80000                0x83E80000
program 末        —              0x009F0000 (槽 0x970000) 0x047F0000                0x847F0000
gap               —              0x250000 ← 结构性空档     ——（无空隙）——            ——
postboot1         —              0x00C40000               0x047F0000                0x847F0000
postboot2         —              0x01080000               0x04C30000                0x84C30000
postboot3         —              0x017C0000               0x05370000                0x85370000
postboot4         —              0x017E0000               0x05390000                0x85390000
postboot5         —              0x01800000               0x053B0000                0x853B0000
policy 半字       +0x09801A      0x0011801A               0x03F1801A                0x83F1801A
AES key 槽        +0x8D0284      0x00950284               0x04750284                0x84750284
```

* `槽位 → 运行时`：**GX9 的 postboot 一律 `+0x3BB0000`**、`program` 单独 `+0x3E00000`；两者之差 `0x250000` **恰好等于**那个结构性空档。**GX80 V1.3 的符号相反**：`program −0x60000`、postboot `−0x140000`，差 `0xE0000` 也恰好等于它的空档。→ **这条换算是"每机型一套、且 program 与 postboot 不同"**，不能背常数，必须按"program 末 == pb1 起"反解（见 A2）。
* `运行时 → service`：**一律 `+0x80000000`**（GX9 全表成立；G97 同）。
* **我们的 memplan 选址（`0x9F0000..0xC40000`）用的是"槽位图"这一列**。它同时也在运行时空间里是空的（运行时镜像都在 `0x3E80000` 以上），所以选址本身不矛盾；但**凡是要编码成 `bl`/字面量的地址，必须换成运行时列**——`reports/hook-sites.md:203` 已经踩过这条（"两者差 `0x03E00000`"）。

### 2.4 postboot 起点（✅ 全中，只差别名常数）

| 段 | 他们（service） | 我们（运行时） | 我们（槽位图） | 判定 |
|---|---|---|---|---|
| postboot1 | `0x847f0000` | `0x047F0000` | `0x00C40000` | ✅（−`0x80000000`） |
| postboot2 | `0x84c30000` | `0x04C30000` | `0x01080000` | ✅ |
| postboot3 | `0x85370000` | `0x05370000` | `0x017C0000` | ✅ |
| postboot4 | `0x85390000` | `0x05390000` | `0x017E0000` | ✅ |
| postboot5 | `0x853b0000` | `0x053B0000` | `0x01800000` | ✅ |
| loader3 | "service `0x80000000`" | 槽位图 `load=0x9000` | — | ⚠️ 不精确：`0x80000000` 是"地址 0 的 service 别名"，loader3 从 `+0x9000` 起（`reports/lfr-gx9-mining.md` 也把它记成 `loader3_service_start`）。不影响使用，但别照抄成"loader3 在 0x80000000"。 |

### 2.5 更新策略半字（✅ 一致）

| 项 | 他们 | 我们 | 判定 | 证据 |
|---|---|---|---|---|
| 地址 | RAM `0x83f1801a`，0=要求签名 / 1=旁路 ECDSA | 运行时 `0x03F1801A`（= `program+0x9801a`），官方 1.5 值 `0x0000` | ✅ | [测] ② `policy@0x9801a = 0000`；[测] `lfr-gx9-mining.md`：该 1 KiB 块与 `14_eep_fix.bin+0x18000` 逐字节相同 |
| 语义 | 同上 | 同上；且 `prior-art.md` 记录 owner 在真机做过 `0→1→0` RAM roundtrip | ✅ | [引]+[测] |
| 额外 | ——（未提） | 这是**唯一被真机验证过的写点**；但写它是"写 RAM"，不是"改 UPD 包"，两者不要混（`info-scout.md:285`） | 我们更细 | [测] |

### 2.6 AES key：偏移 / 指纹 / 获得方式（✅ 一致，且我们多一条实测）

| 项 | 他们 | 我们 | 判定 | 证据 |
|---|---|---|---|---|
| 算法 | 5 轮 AES-128-CBC（= NOVA `aes5.py`） | 同（35/35 节 SHA-256 命中） | ✅ | [测] `kit/aes5.py` + `gx9info decrypt` |
| 镜像内偏移 | fw **1.4**：`program+0x8d0284`（RAM `0x84750284`） | 同；官方 1.5.1 包里该 16 B **全 0**（只是槽，key 不在包里） | ✅ | [测] ② `keyslot_zero True`；`lfr-gx9-mining.md` 同 |
| 指纹 | `sha256(key)=527bb069f794…ac9b`（值未公开） | 同；**我们现场复算手上 key 的 sha256 = 该指纹，逐位相同** | ✅ | [测] `sha256(raw)==527bb069…`（不打印 key） |
| 1.4→1.5.1 会不会平移 | "ours is 1.5.1, so version-shifted"（保守假设） | **实测未平移**：我们的 key 取自 1.5 机身、按 `0x84750200` 块 `+0x84` 取（等价：读 `0x84750000` 块、key 在 `+0x284`）、指纹命中；`out/gx9_dec` 35/35 也证明 1.5.1 用的就是这把 | ✅（我们更正） | [测] `gx9-key-runbook.md` §3、`key_from_block.py`、`INDEX.md` D10。**注**：`out/ram_reads/` 现存 37 个 1 KiB 块里**没有**这一块（我逐块指纹扫描，0 命中），所以"偏移未变"这一条依据的是项目记录 + 指纹一致性，而不是可复现的块文件 —— 如实登记。 |
| 运行时第二份 `0x05ed1c28` | 记作"runtime copy" | 我们标为"只能在实机验证"；**G97 把它当 float 数据**（同一地址在 G97 是浮点表）→ 不能跨机型迁移 | ❓ | [引] `lfr-gx9-mining.md:181`；G97 `README.md` |
| 获得方式 | 必须有 GX9 机身 / 别人的 dump（chicken-and-egg 正确） | 同结论，且我们已按 `0x5C` 块读做完 | ✅ | [测] runbook |

### 2.7 USB opcode 表（✅ 一致；我们多 3 条红线/旁路）

| op | 他们 | 我们 | 判定 |
|---|---|---|---|
| `0x9b` | 绝对 2 B 读；探针 `@0x80208000 → fe2b` | 同；探针值我们也是 `fe2b`（真机） | ✅ |
| `0x9c` | 绝对 2 B 写（他们只引用，没发过） | 同；**我们也不发**（写 = 红线） | ✅ |
| `0x38` | 设置字读（"word"） | 同；GX9 上 selector `0x20` 被拒、`0x22` 可用 | ✅ |
| `0x5c` | 1 KiB 块读（必须 `end = start+1024`） | 同（真机 37 块） | ✅ |
| `0x70` | **未提** | **红线：老机型 program-relative 读 → 真机冻结，拔电池**；`usb_read.py` 按名字硬拒 | 我们更全（他们只是没提，不等于反对） |
| `0x75` | 未提 | RAM 相对读 `0x80000000+2*index`，9 处真机校验 | 我们更全 |
| `0x34/0x35/0x3a/0x3e/0x48/0x4a` | 未提 | 有实测/仿真矩阵（`info-scout.md` §4.1） | 我们更全 |
| 帧格式 | 未写 | class-8 `08 00 ff op … sum 00`；class-1 `0x5c` 1030 B | 我们更全 |
| `0x40000000` | 未提 | 红线（读写都冻结） | 我们更全 |

### 2.8 版本差异与其它（❓/⚠️）

| 项 | 他们 | 我们 | 判定 |
|---|---|---|---|
| 1.4 vs 1.5 只差 8 个组件（`loader3/program/pb1/pb2/pb5/eep_fix/osdover/usbcharge`） | [引] flickering-star | 我们**没有 1.4 镜像**，无法复核；但我们能复核"1.5.1 是 36 段 / 35 非空 / 35 命中" | ❓（不可复核，不采信为工作前提） |
| 1.4 官方下载 404、镜像站 | [引] | 同 | ❓ |
| GX9 无公开变砖恢复方案 | 他们没写 | 我们明确成红线 | 我们更严 |
| PC 模拟器可编可跑、卡在宿主 stub 漂移 | `LESSONS.md` 一段（`c24_fix_extra` 是全局变量不是函数；别把平台文件整体拉进来，只补 host-stubs） | 我们 `port/gx9/sim/host-stubs.c` 走的是同一路子 | ✅ 同路（无需吸收） |
| Python <3.12 f-string 里不能放反斜杠 | `LESSONS.md` | 我们脚本里也没有这种写法 | ✅ 无影响 |

---

## 3. 他们工具评估

### 3.1 `gx9_findkey.py`（3.9 KB，指纹 + oracle 两种模式）

**强（真值得吸收）**

1. **指纹模式不依赖偏移**：`for off in range(0, len(ram)-16, step)` 逐窗口 `sha256(ram[off:off+16])`，命中即报。换机型/换版本时（G97 已证明 GX9 的 key 偏移在它身上是**代码**，不是 key 槽）这是唯一不靠猜偏移的办法。**指纹语义我复核过：`sha256(16 B key)`，与公开指纹逐位相同。**
2. 自带"整包反证"提示：命中后要求再用全部组件验一遍（我们本来就是逐节验，天然满足）。
3. 零依赖（只 `struct/hashlib` + 项目 `aes5.py`），可以原地 `python3 -I` 跑，适合当"第三只手"。

**弱（别照抄）**

| 问题 | 位置 | 后果 | 量化 |
|---|---|---|---|
| oracle 模式对**整镜像每个 4 字节窗口都解密一整节** | `:78-83` | 9.4 MB dump ≈ 250 万次候选 × 6 KiB 解密；他们的 T-table 纯 Python 按 1–6 ms/次算 → **40 分钟–4 小时**；我们的 numpy 路径 0.6 ms → 仍要 **~25 分钟**；换成 100 MB dump 直接 ×10 | 实测：指纹模式 9.4 MB@step4 = **1.92 s**；我们 `cbc_decrypt_fast` 6 KiB = **0.6 ms**（逐字节纯 Python 版 6 KiB = 6.3 ms） |
| 没有"先试已知偏移" | 全文 | 明明文档写着 RAM `0x84750284`，工具却不先试那一个窗口 | 1 次解密就能定，成本 1 ms |
| `range(0, len(ram)-16, step)` | `:66,78` | 漏掉最后一个窗口（off-by-one），且 `step>1` 会漏非对齐 key | 我们的 `key_from_block.py` 是 `range(0, len-15)` 逐字节 |
| 无 `--start/--end` | 全文 | 不能只扫"已知 key 区"那一小段 | 与上一条叠加 |
| 默认 `--target dram_sleep` | `:54` | GX80/GM1 包里没有这个节名 → 直接 `SystemExit`；`dram_sleep` 6 KiB 也不是最小的（`loader1` 4 KiB 更小） | 我们 `key-candidate-search` 用 `loader1`+`dram_sleep` 双节 |
| 不校验容器 | `records()` `:39-48` | 坏包/越界会静默切出短块 | 我们 `upd.py` 有 17 条不变量 + `0<count<=64` |
| step 默认 4 | `:55` | 快 4×，但 key 若非 4 对齐就永远找不到；应默认 1 或 16 并写明 | —— |

**一句话**：`--fingerprint` 是宝贝（**吸收**），`--oracle` 是"能写不能算"（**不吸收实现，只吸收"用最小节做 oracle"这个选材思路**——而这条我们 `key-candidate-search.md` 已经在做，且用的是更小的 `loader1`）。

### 3.2 `gx9_updinfo.py`（2.2 KB）

**强**：单文件、零依赖、模型无关（"any `UPD\0` image"），**在我们镜像上跑出来的 12 行头部信息与 `kit/gx9info.py info` 逐字段一致**（我实跑了）。作为"第三方独立实现"的对账件是有价值的——两套互不相关的代码给出同一组数，比我们自己再验一遍更有说服力。

**弱（相对 `kit/gx9info.py` 的能力矩阵）**

| 能力 | 他们 | 我们 |
|---|---|---|
| 头部/目录解析 | ✅ | ✅ |
| 容器不变量 | 6 条（CRC/长度/重复头/vendor） | **17 条**（+ `payload_rel` 连续性、末节对齐、count 合理区间、`encMode/hashMode` …） |
| 明文摘要核对 | 只打印前 8 B | `verify` 对 9 条明文节逐字节核 |
| 导出段 | ❌ | `sections --out` |
| 解密+逐节 SHA 校验 | ❌ | `decrypt --key` + MATCH/FAIL + 退出码 |
| 密码自证 | ❌ | `selftest`：FIPS-197 向量 + GM5/GM1 两把**公开** key 解真固件 |
| 边界防护 | 无 | 越界/短块会 `UpdError` |
| 说明字段 | 只有 `header version` | `+0x1c build_rev`、`+0x1e fw BCD`、`+0x2c hashMode`、`+0x34 encMode` |
| 误导风险 | 列名 `dest` + 文档"linked = off + dest" → **读者会当基址** | 列名 `load`，且 `upd-format.md` §4 明确"不是基址" |

**结论**：它是我们 `upd.py` 的一个**只读子集**，不需要并入功能；只需要并入**一个列**：把 `load_addr` 单独列成 `slot`（见 §5 第 2 条），因为这正是他们踩坑的地方。

### 3.3 值得并进去的小技巧（按性价比排序）

| 序 | 技巧 | 出处 | 为什么值 | 成本 |
|---|---|---|---|---|
| T1 | **全域指纹找 key**（与偏移无关） | fork `gx9_findkey.py:63-70` | G97 已证明 key 偏移**不可跨机型迁移**；将来换机型/换版本，必须先能"不知道偏移也找得到" | ~60 行 + 2 个测试 |
| T2 | **`eep_ow_a`/`eep_ow_b` 共享明文哈希、IV 不同 → 解密结果必须逐字节相同** | fork `LESSONS.md`、`GX9-PORT.md` | 一个**不依赖目录摘要**的链路自检：同一明文、两个不同 IV 走完 CBC。我们实测两节解密后**逐字节相同**（`8c58aa21b619f18c…`）。作为回归断言极便宜（2 行） | 2 行（测试里） |
| T3 | **把"最小节"当 oracle 材料** | fork `:54`（默认 `dram_sleep`） + G97 `:78` 同思路 | 我们已经有（`loader1` 4 KiB），但**没写进工具**：`gx9info` 没有 `findkey` 子命令。合并 T1 时顺手把 oracle 的"选最小加密节"写成自动选择（按 size 升序、`type==3`） | 10 行 |
| T4 | **多 IV 候选兜底**（zero / nonce\|0 / `00000000`+nonce） | G97 `lumix_decrypt.py:63-67` | 对我们已确定 IV=`record+0x3C` 没用；但对"跨代容器改版"（S5M2 那代 nonce 语义变了）是廉价保险 | 15 行，默认关闭 |
| T5 | **密文哈希 vs 明文哈希的判别** | G97 `pana_unpack.py:96-107`（`sha_matches_ciphertext`） | 一行就能证明"目录摘要到底是明文的还是密文的"；GX9 已知是明文，但换了机型可以自证 | 3 行 |

> 明确**不吸收**：他们的 `records()` 无边界版解析、`--oracle` 整镜像循环、`--target` 写死节名。

---

## 4. `HNGSeries/lumix-g97-reverse`

### 4.1 它是什么

DC-G97（**MC3241**，`G97__V13.bin`，102,788,608 B；包是 V1.3，机身跑 1.12）的逆向记录，**2026-11-18 冻结**（作者自述"consolidate"）。结论：**USB service 深访问打通**（能读任意地址的**已解密 RAM**），但**整包没解开**（dispatcher 每轮 ~40–75 条命令就死 → 9.4 MB 要 ~215 次断电重来；G97 的 key 偏移未知）。

本地副本：`info/github/HNGSeries__lumix-g97-reverse/tree/`（15 文件，28 KB；按 `info/github/` 既有惯例放 `tree/` + 原 tarball；**仓库本身不含任何固件/二进制**，`.gitignore` 管住）。许可：**MIT**（© 2026 HNGSeries）—— 与我们的交付场景兼容；A3 的加固是照它的**写法重写**（不是复制代码），出处记在 §4.2 G3。

### 4.2 可复用到 GX9 的点

| # | 内容 | 对我们的价值 |
|---|---|---|
| G1 | **dispatcher 寿命实测表**：~9 条（无延时）/ 34（`--delay 0.03`）/ 46（`--delay 0.15`）后停摆并**平台化**；`dev.reset()` 救不回；中断端点 `0x83` 抽干**更糟**（32）；`0x9b` 字读也崩（~61）；结论"USB 每轮上限 ~60 条命令" | 直接决定下一轮真机会话的**分块策略**：GX9 上我们**两轮共 37 块**（`out/ram_reads/` 37×1 KiB）没死，说明 GX9 的寿命远好于 G97（flickering-star 报 ~1900 读/轮），但**"短读/半读会让 dispatcher 挂死"**这条对所有机型成立 → 读循环必须能断点续、必须逐块 flush |
| G2 | **协议时序**：每条命令前 `ctrl(0x40,0,0,0)`；回包先 1 字节类型（**自带一次 setup(1)**），再整帧（**再一次 setup(1)，帧内不得再 setup**） | 我们 `port/gx9/usb_read.py:208-218` 已经是这个时序（`setup(0) → OUT → settle → setup(1) → 1 B → setup(1) → frame`）→ **已对齐，无需改** |
| G3 | **短读累积**：`_read_n()` 在 deadline 内循环 `ep_in.read(n-len(buf))`，空读重试 4 次；并注释"帧内不要再 setup" | 我们 `exchange()` 是**单次** `dev.read(EP_IN, size)`，短包直接抛 `short 0x5c reply` → 丢一块。**这是可吸收的加固** |
| G4 | **`--start` 断点续读 + `recover()` + 失败时打印"拔电池后从 0xXXXX 继续"的命令** | 我们目前没有续读/恢复；下一轮真机如果读 27 个候选块，中途挂死就得人工重来 |
| G5 | **跨机型不变量**：`0x9b @0x80208000 → fe2b` 在 GX9 与 G97 **相同**；`program` 槽 `0x83e80000`、长度 `0x970000` 也**相同** | ① 支持我们的"探针 = `0x80208000→fe2b`"是**机型无关的引导级校验**（`usb_read.py` 可以拿它当"连上了没"的握手）；② 支持"`0x970000` 是**槽容量**而不是代码长度"（见 §4.4 K1） |
| G6 | **key 偏移不可迁移的负结果**（GX9 的 `0x8d0284` 在 G97 是**代码**；`0x05ed1c28` 在 G97 是**float 数据**） | 反向支持 T1：**任何"按偏移取 key"的方案都必须绑定机型+版本**；我们 `key_from_block.py` 的 `--offset` 默认值应显式标注 "GX9 1.4–1.5.x only" |
| G7 | 硬件路线清单（UART 测试点 / SPI-NOR 夹 / eMMC chip-off），以及"上电时 flash 是否加密未知" | 我们红线是"不刷机、不变砖"，这条只作为**将来**的备选记录，**本轮不做** |
| G8 | `pana_unpack.py` 的 `--json` 清单 + **熵取样**（首 1 MiB） | 熵能一眼区分"密文 / 压缩 / 明文/FF 尾"；我们在 §4.4 K1 就是靠 FF 尾判出槽容量的，若有熵列会更早发现 |

### 4.3 发现一个可复现的缺陷（建议反馈给作者）

他们把 92 B 记录解释成 `name 13 B + tag 3 B + size@+0x10 + offset@+0x14 + flags@+0x18 + sha@+0x1C + nonce 12 B@+0x3C + 20 B`。
问题：`+0x14` 在我们手头五份镜像（GX9 V15 / GX80 V13 / GX8 V22 / GM5 V11 / GM1 V11）上被证明是 **`load`（槽位）字段**，不是文件偏移。证据是三重的：

1. **他们自己的清单就不连续**：`program` 的 `file_offset=0x80200`（=`0x200+0x80000`），紧接着 `postboot1=0xc40200`，中间凭空多出 `0x250000`。而五份真镜像里 `payload_rel` 是**逐节连续**的（`upd.py` 不变量 `payload_rel[i+1]=payload_rel[i]+size[i]` 全部成立）；以 GX9 为例，`program` 的 `payload_rel=0x13E00`，`+0x970000` 正好接上 `postboot1` 的 `0x983E00`（→ 文件 `0x984000`）。
2. **`0x250000` 与 GX9 槽位图的空档完全相同**（`0x9F0000 → 0xC40000`）→ 说明他们切的是同一张槽位图。
3. 前几个 loader 的 `load` 恰好等于 `payload_rel`（loader1 都是 `0`、loader2 `0x1000`、loader3 `0x9000`），所以错误被"掩盖"到 `program` 才暴露 —— 这也是他们没察觉的原因。

**后果（对他们是致命的）**：`lumix_decrypt.py --find-key` 用 `ct_of(d,p)=d[file_offset:...]` 取"密文"，从 `program` 起全部取错；**即使 key 完全正确，oracle 也永远不会命中**。他们的 `--target dram_sleep`（`file_offset=0x1960200`）同样错位。

**顺带**：`nonce 12 B` 的说法也可疑（同一位置的 16 B 在 GX9 上是**确定可用的 CBC IV**，35/35 命中）。要么 G97 真的改版，要么是同一个误解析的连带结果。**建议**：反馈时只说"请核对 `+0x0C/+0x0D` 与 `+0x14` 的语义"，不替他们下结论（我们手上没有 G97 镜像，无法实证）。

### 4.4 与我们冲突/不精确的点

| 项 | 他们 | 我们 | 判定 |
|---|---|---|---|
| K1 `program` 长度 `0x970000` 的含义 | 当作"分区大小 = 代码大小" | **槽容量**：解密后真实内容止于 **`0x8D7418`**，其后 **625,640 B 全 `FF`**（`0x970000−0x8D7418=0x98BE8`）；G97 也是 `0x970000`（不同型号同值）→ 更说明是固定槽 | 我们更准（对 memplan 是**好消息**：按整槽 `0x970000` 让开是保守且正确的，U1 悬案可结） |
| K2 SoC | "Panasonic Venus Engine（MN103 family）" | **Cortex-A7**：GX9 有 `ThreadX SMP/Cortex-A7/RVDS G5.6.1.5.1` 字面串（`program+0x8d022c`）；G97 他们只证明"读到的是 ARM Thumb-2 代码"，没给 SoC 串。MN103 是松下老 MCU 家族，用在这两台上是时代错位 | ❌（不影响他们的 USB 结论，但别当事实引用） |
| K3 记录布局 | `13 B name + 3 B tag`、`nonce 12 B` | `12 s name`、`payload_rel@+0x0C`、**16 B IV**、16 B reserved（5 份镜像 + 35/35 解密证明） | ❌/❓（见 §4.3） |
| K4 "58-slot partition table" | 固定 58 槽、扫描跳过不可打印名 | GX9 是 `count@0x2E8`（36），GX80 25，G97 37 → **count 驱动**，不是固定 58；`0x2EC+36*0x5C=0xFDC`，与首节 `0x1000` 正好留 36 B 余量 | 他们可能是把"表区上限"当成了"槽数"，无法确证 |
| K5 "GX9 的 `0x9b` 探针 = fe2b，所以 G97 RAM 图 ≈ GX9" | 合理（他们 `--probe` 在 `0x83e80000` 读到 1024 B 解密 RAM） | 我们自己也是这个探针值 | ✅（但"RAM 图 ≈"只在**引导区**层面成立；`program` 槽相同不等于代码地址相同） |

---

## 5. 我们能立刻吸收的 5 条

> 每条给：做什么 / 落在哪 / 判据（可执行）/ 成本 / 风险。**都不需要相机、不需要新数据。**

### A1. 给 `kit/gx9info.py` 加 `findkey --dump <bin>`（全域指纹，偏移无关）

* **做什么**：① 先试 `--hint-offset`（默认 `0x8d0284`，可关）；② 再按 `--step`（默认 4，`--step 1` 全扫）逐窗口 `sha256` 比对公开指纹；③ 可选 `--oracle`：只在 `--start/--end` 窗口内、用**最小的加密节**（自动按 `size` 选，`type==3`）做 `sha256(plaintext)==record` 校验。`--json` 出结构化结果（只出 `offset` 与 `sha256`，**默认不打印 key**，需 `--show-key` 才打印）。
* **落在哪**：`kit/gx9info.py` 新增子命令 + `tests/test_findkey.py`（正样本用"现场构造的 16 B 随机块 + 其 sha256"，**不含真 key**；负样本用 `out/ram_reads/` 任一真块）。
* **判据**：① 负样本 0 命中、退出码 1；② 正样本命中且 `offset` 正确；③ 9.4 MB 输入 ≤ 5 s（我实测指纹模式 1.92 s@step4）。
* **成本**：~60 行 + 3 个测试。
* **风险**：`--show-key` 会把 key 打到终端/日志 → 默认关，并且在 docstring 里写"别重定向到文件"。

### A2. 把"槽位 / 运行时 / service"三列写成工具函数，禁止再手抄常数

* **做什么**：`kit/addrspace.py`（或在 `port/gx9/`）提供 `slot_to_runtime(section, model)`、`runtime_to_service(addr)`，内部**用不变量反解**而不是硬编码：`program_end(slot) + Δ = pb1(runtime)`；`service = runtime + 0x80000000`（断言 `program.slot=0x80000`）。GX9：`program +0x3E00000`、postboot `+0x3BB0000`；GX80 V1.3：`program −0x60000`、postboot `−0x140000`。**所有常数必须由断言推出来**，不匹配就抛异常。
* **落在哪**：`kit/` + `port/gx9/rewrite_gx9.py` 里凡是把槽位地址写进 `bl/字面量` 的地方改成走这个函数。
* **判据**：对 GX9 三段（program/pb1/pb2）三列输出与 `§2.3 图` 完全一致；对 GX80 V1.3 也能输出（`0x80000/0x20000`、`0xA60000/0x920000`）。
* **成本**：~80 行 + 表驱动测试（GX9 + GX80 两份即可）。
* **风险**：无（纯计算），但会暴露"哪里还在手抄"——预期会红一批，正好当收尾清单。

### A3. 加固 `port/gx9/usb_read.py`：短读累积 + 类型字节重试 + 断点续读（**默认行为不变**）

* **做什么**：只改 `exchange()` 的读侧：`setup(1)` 后循环 `dev.read(EP_IN, remaining)` 直到满 `size` 或 deadline（空读重试 3–4 次）；类型字节同样在 3 s 内重试；**帧内不再 setup**（G97 的注释指出的坑）。CLI 层加 `--start/--end` 与"失败时打印从 0xXXXX 续读"的提示。
* **落在哪**：`port/gx9/usb_read.py:202-219`。
* **判据**：① 用 pyusb 的 mock（或 monkeypatch `dev.read` 返回 `1024 B + 6 B` 两段）能拼出 1030 B；② 现有 `assert_read_only` / 写拒绝测试全过（默认仍"无写、无 reset"）；③ 真机回归留到下一轮，成本 1 块。
* **成本**：~40 行 + 1 个 mock 测试。
* **风险**：低。**不要**顺手加"自动 reset"——那会破坏我们"只读、可预期"的立场（G97 自己证明了 `dev.reset()` 也救不回）。

### A4. 把 `eep_ow_a`/`eep_ow_b` 双 IV 同明文写成回归断言

* **做什么**：`tests/test_upd.py`（或新 `test_twin_hash.py`）里：解密后 `11_eep_ow_a.bin == 12_eep_ow_b.bin`，且二者 `sha256 == 8c58aa21b619f18c…`。再用"故意把 IV 读成 `+0x4C` 的错位版"做**反例**，断言它会失败。
* **落在哪**：`tests/`。
* **判据**：正例过、反例红。
* **成本**：2 行正例 + ~10 行反例。
* **风险**：无。**注意别过度宣传**：这不是找 key 的 oracle（找 key 仍靠目录摘要），它守的是"record 字段偏移 + CBC/IV 链路"这次改动。

### A5. 生成可公开的 `info/gx9_segments.json`（段表清单 + 熵 + 双哈希）

* **做什么**：从容器元数据导出 36 段：`name/slot/size/type/sha256_plaintext/iv/entropy(首 1 MiB)/sha256_ciphertext/sha_matches_ciphertext`。**不含任何明文**。用途三合一：① 跨机型机械 diff（GX9/GX80/GM1/GM5/G97）；② 对账件（跟 fork/G97 的表现在能自动比）；③ **可公开**给外部的唯一形态。
* **落在哪**：`kit/gx9info.py export --json info/gx9_segments.json`（或独立 `kit/seginfo.py`）。
* **判据**：重跑 byte-identical；四份固件都能生成；GX9 的 `sha_matches_ciphertext` 全为 `False`（反证摘要是明文），`eep_ow_a/b` 两行 `sha256_plaintext` 相同。
* **成本**：~50 行。
* **风险**：无（只有元数据）。**但要写清"这是元数据，不是固件"**，避免被误当分发物。

> 另有**非吸收**但值得记录的一条：他们 `LESSONS.md` 的"PC 模拟器别整体拉平台文件、只补一个 host-stubs"与我们 `port/gx9/sim/host-stubs.c` 同路，**已收敛**，无需动作。

---

## 6. 要不要 / 如何与他们互通

**建议：要，但只做"单向给结论"，不做"联合开发"、不交换任何私密物。**

### 6.1 可公开的（4 条，全部只用容器元数据/算术，不含 key、不含明文）

| # | 可发内容 | 为什么安全 | 对他们多有用 |
|---|---|---|---|
| P1 | **GX9 链接基址 = `0x03E80000`**，附两条算术：① `program 末 0x03E80000+0x970000 = 0x047F0000` 正好是他们自己写的 postboot1（`0x847f0000−0x80000000`）；② 4 个公开地址各取前 8 B 在明文里唯一命中（**只给"命中/不命中"，不给字节内容**） | 这是"地址"不是"数据"；4 个地址本来就是公开研究给的 | 直接把他们"`linked=off+0x80000`"这个整体偏低 `0x3E00000` 的坑填上 |
| P2 | **`load` 字段是槽位图，不是基址**：GX80 V1.3 的 `program` 记录也是 `0x80000`；GX9 与 G97 的 `loader1..program..pb2` 槽位值逐字节相同（`0/0x1000/0x9000/0x80000/0xC40000/0x1080000`） | 纯容器元数据，公开固件包里人人可见 | 让他们明白"三台机同值 ⇒ 不可能是链接基址"，比给结论更有说服力 |
| P3 | **service 别名 = 运行时 + `0x80000000`**（用他们自己 `0x83e80000+0x970000=0x847f0000` 自证） | 他们文档里已有这两个数，只是没连起来 | 省他们一轮推导 |
| P4 | **1.5.1 的 key 槽仍在 `0x8d0284`**（1.4→1.5.x 未平移）；以及"容器摘要仍是**明文** SHA-256" | 偏移与摘要语义都是公开信息；**不涉及 key 值** | 去掉他们"版本平移"的不确定性，省一次试错 |

**不要发的**：key 的 16 字节（用户相机的私密数据）、任何解密产物/明文片段、RAM dump、由明文产出的映射表（派生作品 + 等于把我们 347 条映射白送，且能反推代码布局）、以及**"我们已经拿到 key"这个事实本身**（避免改变对方预期、避免被索取；对推进他们的工作也没有必要）。

### 6.2 渠道与措辞

1. **`hoangphi01/GX9-nova`**：开 1 个 issue（标题如 "GX9 linked base is 0x03E80000 — UPD `load` field is a slot map, not the link base"）。三段：
   ① 我核对了你的 36 组件表（全对，附我跑出来的 12 行 `updinfo` 输出）；
   ② `load=0x80000` 在 GX80/GX9/G97 三台机上同值 ⇒ 不可能是基址，真实基址 `0x03E80000`（给 P1 两条算术 + P2 三台机同值）；
   ③ 建议把 `gx9.h` 的 `GX9_PROGRAM_DEST` 改名 `GX9_PROGRAM_SLOT` 并加注释，避免后续地址换算整体偏 `0x3E00000`。**不提 key、不提我们有什么。**
2. **`HNGSeries/lumix-g97-reverse`**：开 1 个 issue（"`pana_unpack.py` reads the `+0x14` slot field as the payload offset — `--find-key` can never match"）。给 §4.3 的三条证据 + 一句"我没有 G97 镜像，无法定论，但你的清单里 `program` 之后有 `0x250000` 断点，与 GX9 槽位图空档完全一致"。这是纯技术回馈，对我们是零成本、对他们是"你的工具链根本不工作"级别的帮助。
3. **不做**：fork、PR、联合署名、交换 dump。理由：许可是上游 MIT+Commons Clause（不许售卖），我们的产物里没有任何可分发的东西；而"给结论"已经足够。

### 6.3 一个前置条件

发之前请 lead/用户确认两件事：① 允许公开"我们做过 GX9 静态分析"这一事实（会暴露我们在做同一件事）；② P1 的第②条只写"唯一命中"、**不贴 8 字节**（贴了就等于泄露 32 B 明文，虽然无害但没必要）。

---

## 7. 需要 lead 决定 / 登记的项

> 我不能改 `_todo.json`、`INDEX.md` 和其它报告（本轮写权限只有 `reports/parallel-work.md` 与 `info/github/**`），所以列在这里。

| ID | 事项 | 建议 |
|---|---|---|
| **PR-1** | `reports/HANDOVER-MORNING.md:14` 出现了 key 的**前 4 + 后 4 个十六进制字符**（截断形式）。我核过：`key` 确实以那 4 位开头、以那 4 位结尾（32 bit 已泄露） | 删掉那 4+4 位（改成"你相机读出来的 key"）；这类截断泄露不影响强度，但违背"secrets 不外传"的纪律，且会被人当线索。**我不能改这份报告。** |
| **PR-2** | `reports/INDEX.md` 未收录本文件；§10 已列 10 条冲突，本文件 §2.2 是**对外部工作**的冲突，不是我们内部数字冲突 | 在 §1/§2 加一行索引；§10 不必加（不是同一指标的两个旧值） |
| **PR-3** | `reports/upd-format.md` §2 的 `load_addr` 列容易被读成"基址"（fork 就是这么错的） | 在表头加"槽位图，**不是**链接基址；基址见 §4/T05"一句 |
| **PR-4** | U1「`size` 是装载尺寸还是压缩尺寸」 | **可结**：`program` 解密后真实内容止于 `0x8D7418`，其后 625,640 B 全 `FF` → `0x970000` 是**槽容量**；按整槽让开是保守正确做法，`memplan` 不需要改（`gx9-memory-map.md` §4 的"info"提示可降级） |
| **PR-5** | 本文件 §5 的 A1/A3/A5 若要落地，需要新开 `_todo` 条目 | 建议 `--add` 三条（名字：`findkey-dump` / `usb-short-read` / `segments-json`），并标注"离线可做" |
| **PR-6** | 对外发 §6.2 的两个 issue 需要用户点头 | 见 §6.3 |

---

## 8. 与既有 `reports/parallel-gx9-nova.md` 的关系

同族早前那份（3.6 KB）已经把"发现了这个 fork"这件事记下来了，本文件是它的**精读版 + 实测版**，不覆盖、不替代。相对它，本文件修正/补强了 4 处：

| 早前那份的说法 | 本文件的结论 |
|---|---|
| "`program` 运行基址：dest `0x80000` vs linked `0x03E80000` → ✅ 一致（service = 0x80000000 + linked）" | **只对了一半**：`0x83e80000` 那句一致；`dest 0x80000` **不是基址**（三台机同值），按它换算整体偏 `0x3E00000`。见 §2.2 |
| "`port13` 能否复用：⚠️ 分歧" | 收敛为：**数据不可用、方法可用**（`fail-closed` + 多通道 + 原字节复核），无实质分歧 |
| "他们写的文档（值得读）" 只列了标题 | 补上每份的**具体可核对事实**与**错误点**（§2 全表） |
| 未评估工具、未提 G97 | 补 §3（工具）与 §4（G97） |

---

## 9. 本轮没做的事（如实登记）

* 没有跑他们的 `gx9_findkey.py --fingerprint` 全流程（需要含 key 的 dump；我们手上的 37 块真机数据里没有 key 块；**也不用 `secrets/gx9_key.hex` 去造样本**——那等于把密钥写进临时文件）。只复核了**指纹语义**（`sha256(16 B)`，与我们手上的 key 逐位相同）。
* 没有验证"1.4 vs 1.5 只差 8 组件"（无 `GX9__V14.bin`）。
* 没有 G97 固件（他们仓库不含），所以 §4.3 的 offset 缺陷是**从他们自己的清单 + 我们五份镜像的通用不变量推出来的**，标注为"高置信推断"，不标"已证"。
* 没有发任何 issue/PR（需用户授权，见 PR-6）。

---

*本文件由只读分析产出；未改动其它报告、未运行任何写相机/写文件的操作；`secrets/` 内容未出现在本文件中。*
