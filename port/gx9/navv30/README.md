# navv30 — CAPLUT（备用路线）

> ## ⚠ 本载荷是**备用路线**；2026-12-12 真机已证明 JPEG 自带 LUT，故本路线**暂不需要**。
>
> 真机（lead，2026-12-12）：插 `GX9卡-LUT直通`（**navv28**，`AWAY=1 LUTHOOK=1`）拍的照片在电脑上看
> **整幅反相**；把 JPEG 再反相一次就得到完全自然的照片（白键键盘 / 黑镜头 / 蓝色小球都对）。
> 卡上日志 `lutf=1 apbl=1 awaylut=1 lutstr=4`。⇒ **"照片带 look"已经由 navv28 完成**，不需要再注入
> 拍照 record。本目录保留全部实现与验证，作为**备用**：如果将来某台机身 / 某个固件 / 某条链路上
> JPEG 不再自带 look，这条路线可以按 `reports/navv30-2026-12-12.md` §9 直接捡起来。
>
> **不发布桌面卡**（`mk_cards_navv30.py` 保留不运行）；**不加入 `verify_all.sh`**。
> 产物 `out/GX9LDR_NAVV30.BIN` 仅作离线证据（442 条断言全过），不是交付卡包。

# navv30 — CAPLUT：把 LUT 注进拍照链（取景可见 + 照片也带 look）

> 2026-12-12 · 交付目录 `port/gx9/navv30/` · 发布物 `out/GX9LDR_NAVV30.BIN`
> 基线：**navv28**（`out/GX9LDR_NAVV28.BIN`，sha256 `3d3e56aa…3f67`）**整目录复制**而来；
> 改 `navanav.c` 一个文件 + 新增四个文件（`caplut.c` / `caplut.h` / `caplut_stub.S` /
> `caplut_blob.S`）。`check_navv30.py` B 段逐文件证明其余 64 个源文件与 navv28 逐字节相同。
> **navv2..navv29 一个字节都没有改**：构建对 `port/gx9/navv2..navv29`、`novahold`、`novanav`、
> `hookdraw`、`repo/` 做前后 manifest 校验，对 33 个已发布 BIN 做前后 sha256 校验。
> 真机未跑：全部结论来自真固件字节 + unicorn；未证项见 `reports/navv30-2026-12-12.md` §6。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| CAPLUT 是什么？ | 把**同一张** `a:\NOVALUT.BIN`（同一个 `LUTSTR` 档）喂给**拍照**的 develop record，让固件自己把 729 个节点搬进照片的 section —— 于是 JPEG 也带 look。取景那一半是 navv28 的 AWAY，原样保留。 |
| 怎么做到的？ | 固件 `0x041C7E80` 只认 `record[0x18C] != 0`（它不读任何全局风格）。我们在 `0x04051C82`（record 刚建好）写 `record[0x2A]=0x0C`、`record[0x18C]=&D`、`record[0x190]/[0x194]=0`；在 `0x041D0CC4`（`bl 0x041D10BC` 之前）把 `sec[4]` 从固件会写的 `0x05` 改成 `0x07`。**不写 EEP、不写 `0x074F2544`、不写 `0x05F7EB5C`、不改 `0x041C7E80`。** |
| 为什么多了一个字节？ | ps0c 报告的清单是 **13 字节**；实测必须 **14 字节**：`record[0x2A]` 是固件 `tbb` 分派用的**风格字节**（`0x041C7EC0/CC`），用户是 Standard（`0x0B`）时 `0x041C7E80` **根本不会读 `record[0x18C]`**。我们只改**栈上 record 的副本**，不动相机设置。详见 `reports/navv30-2026-12-12.md` §2 与套件 D5/D6 的负控制。 |
| `CAPLUT=0` 与 navv28 等价吗？ | **逐字节等价**（帧 / 日志 / 站点字 / store audit / 卡文件 / I/O 计数），14 个场景；`test_navv30_equiv.py` **182 条**。 |
| 需要 `LUTHOOK=1` 吗？ | 需要。`LUTHOOK=0` 时 `CAPLUT=1` 无效，日志写 `caplut=skip nolut`，一个站点字节都不读不写（`test_navv30_caplut.py` F 段）。 |
| `CAPLUT_SCOPE=1` 是什么？ | 0（默认）= 只拍照 record（站点 A+B）；1 = 也覆盖 kind-1 record（第二处 record 构建路径 `0x04052412`，站点 C）。 |
| 断言总数？ | 本版新增 **442** 条：静态 108（`check_navv30.py`）+ 等价 182（`test_navv30_equiv.py`）+ CAPLUT 152（`test_navv30_caplut.py`）；另有 navv19..navv28 的父套件原文件未改跑在本 BIN 上（`run_parents.sh`）。 |
| 上机判据？ | **当前不需要跑**（navv28 的 JPEG 已带 look）。若将来重启：`GX9卡-拍照LUT` → 取景整幅反相 + 照片也反相；`GX9卡-拍照LUT-对照`（只差 `CAPLUT=0`）→ 取景仍反相、照片正常。 |

---

## 1. 两张卡（**设计完成、按指示不生成**；只有恢复这条路线时才需要）

| 卡 | CFG | 应该看到什么 |
|---|---|---|
| `GX9卡-拍照LUT` | `AWAY=1 LUTHOOK=1 CAPLUT=1 LUTSTR=4 REAL=0` + 反相 `NOVALUT.BIN` | 取景**整幅反相**；**照片也反相**；相机 OSD 照常 |
| `GX9卡-拍照LUT-对照` | 同上，唯一差别 `CAPLUT=0` | 取景**仍整幅反相**（navv28 的直通）；**照片正常** |

两张卡各 5 个文件：`GX9LDR.BIN`（= `out/GX9LDR_NAVV30.BIN`）、`NOVAHOLD.CFG`、
`NOVALUT.BIN`（反相表，2948 B）、`NOVALANG.BIN`（navv19 的语言包，75008 B）、`怎么做.txt`。

## 2. CFG 键（本版新增两个，默认全关）

| 键 | 默认 | 说明 |
|---|---|---|
| `CAPLUT` | `0` | `1` = 把 LUT 注进拍照 record（**需要 `LUTHOOK=1`**）。`0` = navv28，逐字节等价 |
| `CAPLUT_SCOPE` | `0` | `0` = 只拍照 record；`1` = 也覆盖 kind-1 record（第二处 record 路径 `0x04052394`） |

沿用：`AWAY` / `AWAYKEY` / `AWAYDOT`（navv28）、`LUTHOOK` / `LUTSTR`（navv13/21/26）、
`REAL` / `SAFE` / `IDGATE` / `OSDOFF` / `MUTEKEY` / `UIHOOK` / `SUBMIT_GUARD` 等。

## 3. 日志怎么读

装好之后 `a:\NOVAHOLD.LOG`：

```
caplut=1 caplutscope=0 caplutsite=0x04051C82 caplutsite2=0x041D0CC4 caplutn=2 caplutsel=1
caplutd=0x00AA2DE0 caplutnodes=0x00A9E544 caplutfA=<拍一张 +1> caplutfB=<与 A 相等> caplutfC=0
caplutrel=0x8D
```

| 字段 | 含义 |
|---|---|
| `caplut=` | `1` = 三个/四个站点字已打上；`skip nolut` = `LUTHOOK=0`（没有表可注）；`skip caplutwhy=0x8x` = 其它 fail-closed 拒绝 |
| `caplutn=` | 2（站点 A+B）或 3（+站点 C，`CAPLUT_SCOPE=1`） |
| `caplutd=` / `caplutnodes=` | 我们的 64 B 描述符 `D` / 2916 B 节点缓冲 `N`（= 现有 packer 的输出） |
| `caplutfA/B/C` | 三个 stub 各自的进入计数（stub 自己 +1）。**拍照时 A 必须 +1，且 B 与 A 相等**（记录注入 → 同一次 develop 的 flags 修正） |
| `caplutrel=` | 释放裁决：`0` = 每个站点都读回分析出的原值 |

## 4. 构建与验证

```bash
sh port/gx9/navv30/build_navv30.sh
```

一次做完：编译 → 链接（两次，逐字节一致）→ 密封（GX9S 40 B）→ 静态检查 `check_navv30.py`（108）
→ 等价套件 `test_navv30_equiv.py`（182）→ CAPLUT 套件 `test_navv30_caplut.py`（152）→
父套件 `run_parents.sh`（navv19..navv28）→ `out/caplut-evidence.txt` → 发布
`out/GX9LDR_NAVV30.BIN` + `out/NOVALANG_NAVV30.BIN`（**仅作离线证据**）→ 前后 manifest/BIN 复核。
**不生成桌面卡**（2026-12-12 指示；`mk_cards_navv30.py` 保留但构建不再调用）。

单独跑：

```bash
python port/gx9/navv30/check_navv30.py --elf port/gx9/navv30/out/navv30.elf \
    --bin port/gx9/navv30/out/navv30.bin --sealed port/gx9/navv30/out/navv30.sealed.bin \
    --nm port/gx9/navv30/out/navanav.nm.txt
python port/gx9/navv30/test_navv30_equiv.py --bin port/gx9/navv30/out/navv30.sealed.bin \
    --parent out/GX9LDR_NAVV28.BIN
python port/gx9/navv30/test_navv30_caplut.py --bin port/gx9/navv30/out/navv30.sealed.bin \
    --nm port/gx9/navv30/out/navanav.nm.txt
python port/gx9/navv30/check_cfg_navv30.py "C:\Users\Administrator\Desktop\GX9卡-拍照LUT\NOVAHOLD.CFG" \
    --profile caplut
```

## 5. 上机判据（**备用路线的**判据；当前不需要跑，因为 navv28 的 JPEG 已经带 look）

1. 插 `GX9卡-拍照LUT` 开机：屏幕上是**相机自己的实时取景**（不是我们的菜单、不是冻结帧），
   **整幅反相**（白纸变黑、黑字变白），颜色大体不变；相机 OSD 照常显示。
2. **拍一张照片，回放**：照片**也应当是反相的**。
3. 换 `GX9卡-拍照LUT-对照`：取景**仍反相**，但**照片正常** —— 两张卡的差别只在那一个字节。
4. 点 Fn2 → 我们的菜单；再点 → 回取景；按住 2 s → `Restored: OK`。
5. 日志：`caplut=1` 且拍一张后 `caplutfA` 与 `caplutfB` 都 +1；退出后 `caplutrel=0`、`restore=ok`。

**若照片异常**（花屏 / 偏色 / 元数据异常）：`record+0x190/0x194` 的语义是 **C 级未证**，
第一时间把这两处改回固件原值（本版里就是让 `caplut.c` 不再写它们，或把 `CAPLUT` 设回 0）再试，
确认异常是否消失 —— 详见报告 §6。

## 6. 文件

| 文件 | 说明 |
|---|---|
| `caplut.c` / `caplut.h` | **新增**：站点表、D/N、三个 stub 的安装/释放/刷新、日志访问器；头文件是 WHY/证据块 |
| `caplut_stub.S` / `caplut_blob.S` | **新增**：三个近地址 stub 的汇编与内嵌 |
| `navanav.c` | 修改：两个 CFG 键、安装接线、释放接线、`caplut=` 日志、菜单改动后的 `caplut_refresh()` |
| `navv30_harness.py` | unicorn 机器 = navv28 的 + 真 `03_program.bin` 载入 + 近页 0xFF + `run_to()` |
| `check_navv30.py` | 静态检查 108 条（差异图 / CFG / 启动顺序 / 注入清单 / stub 目标码 / 写门 / 释放 / RAM / 视频路径） |
| `test_navv30_equiv.py` | `CAPLUT=0` == navv28 逐字节，14 场景，182 条 |
| `test_navv30_caplut.py` | CAPLUT 行为，152 条（A–H 八段） |
| `check_cfg_navv30.py` | 本版自己的卡检查器（**不动共享 `check_card_cfg.py`**），含 `caplut` / `caplutoff` profile |
| `mk_cards_navv30.py` | 生成两张桌面卡，并在 unicorn 里验证两张卡各自的行为 |
| `run_parents.sh` / `run_inherited.py` | 父套件（navv19..navv28）原文件未改跑在本 BIN 上 |
| `build_navv30.sh` | 一条命令：构建 + 全部验证 + 发布 + 卡 |

## 7. 明确不做 / 未证

- **不改 navv2..navv29**（构建前后 manifest + 33 个 BIN 的 sha256 复核）。
- `CAPLUT=0` 之外不引入任何新默认值；`CAPLUT=1` 也不改相机设置（卡上 `REAL=0`）。
- `record+0x190/0x194`（model/version）：**C 级**，全镜像只找到写点，没有读点；先填 0。
- `record[0x2A]=0x0C` 让整条 develop 按"自定义 LUT 风格"处理：**B 级**（与固件自己的 0x0C
  分支一致，但真机上没跑过）。
- **真机未跑**：照片到底反不反相、`caplutfA/B` 在真机上是否增长、两个 0x190/0x194 字段是否
  真的无副作用 —— 全部"未证"，见报告 §6/§7。
