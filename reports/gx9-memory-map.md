# GX9 物理/逻辑内存图与 NOVA 选址方案

> 生成器：`kit/memplan.py`（勿手改，重跑即覆盖）。输入：`reports/gx9_toc.json`（sha256 `c08354c91d083d74…`，36 段）。

## 0. 一页纸结论

| 项 | 值 |
|---|---|
| **首选空洞** | `0x009f0000 .. 0x00c40000`（2424832 B = 2.31 MiB） |
| FAR 池（`.far`, NOLOAD） | `0x009f0000 .. 0x00a12d00`（0x22D00 B） |
| payload 基址（GXLD 头） | **`0x00a13000`** |
| NOVA.BIN 基址 | **`0x00a1f000`** |
| journal / stub | `0x00b1d800` / `0x00b1ef00` |
| 硬上界（对应 0x910000） | `0x00b23000` |
| 余量 | `0x00b33000 .. 0x00c40000` = 1101824 B |

**为什么是它**：它是段表里唯一一个同时满足 ①不压任何 type=2/3 段、②不碰 osdover/osddata/Linux/focus_selec、③装得下 NOVA 现有相对布局（FAR 0x22D00 + monitor gap 0xC000 + 0x104000 上界 + 0x10000 PC 工具窗）的空洞。

## 1. GX9 段表（36 段，type 2=明文 / 3=加密）

| # | 段 | type | load | size | 装载区间 | 归类 |
|---|---|---|---|---|---|---|
| 0 | `loader1` | 3 | `0x00000000` | 4096 (0x1000) | `0x00000000..0x00001000` | — |
| 1 | `loader2` | 3 | `0x00001000` | 32768 (0x8000) | `0x00001000..0x00009000` | — |
| 2 | `loader3` | 3 | `0x00009000` | 40960 (0xa000) | `0x00009000..0x00013000` | — |
| 3 | `program` | 3 | `0x00080000` | 9895936 (0x970000) | `0x00080000..0x009f0000` | — |
| 4 | `storage` | 2 | `0x00c40000` | 0 (0x0) | `0x00c40000..0x00c40000` | — |
| 5 | `postboot1` | 3 | `0x00c40000` | 4456448 (0x440000) | `0x00c40000..0x01080000` | — |
| 6 | `postboot2` | 3 | `0x01080000` | 7602176 (0x740000) | `0x01080000..0x017c0000` | — |
| 7 | `postboot3` | 3 | `0x017c0000` | 131072 (0x20000) | `0x017c0000..0x017e0000` | — |
| 8 | `postboot4` | 3 | `0x017e0000` | 131072 (0x20000) | `0x017e0000..0x01800000` | — |
| 9 | `postboot5` | 3 | `0x01800000` | 1835008 (0x1c0000) | `0x01800000..0x019c0000` | — |
| 10 | `dram_sleep` | 3 | `0x019c0000` | 6144 (0x1800) | `0x019c0000..0x019c1800` | — |
| 11 | `eep_ow_a` | 3 | `0x019e0000` | 131072 (0x20000) | `0x019e0000..0x01a00000` | — |
| 12 | `eep_ow_b` | 3 | `0x01a00000` | 131072 (0x20000) | `0x01a00000..0x01a20000` | — |
| 13 | `eep_adj` | 3 | `0x01a20000` | 131072 (0x20000) | `0x01a20000..0x01a40000` | — |
| 14 | `eep_fix` | 3 | `0x01a40000` | 131072 (0x20000) | `0x01a40000..0x01a60000` | — |
| 15 | `history` | 2 | `0x01a60000` | 262144 (0x40000) | `0x01a60000..0x01aa0000` | — |
| 16 | `music` | 3 | `0x01aa0000` | 3538944 (0x360000) | `0x01aa0000..0x01e00000` | — |
| 17 | `osdover` | 3 | `0x01e00000` | 8781824 (0x860000) | `0x01e00000..0x02660000` | osdover |
| 18 | `osddata` | 3 | `0x02660000` | 9699328 (0x940000) | `0x02660000..0x02fa0000` | osddata |
| 19 | `fileinfo` | 2 | `0x02fa0000` | 917504 (0xe0000) | `0x02fa0000..0x03080000` | eep_persist |
| 20 | `ninsho_db` | 2 | `0x03080000` | 655360 (0xa0000) | `0x03080000..0x03120000` | eep_persist |
| 21 | `koutei_kao` | 3 | `0x03120000` | 114688 (0x1c000) | `0x03120000..0x0313c000` | eep_persist |
| 22 | `avchd_info` | 2 | `0x03140000` | 16384 (0x4000) | `0x03140000..0x03144000` | eep_persist |
| 23 | `eep_net_a` | 2 | `0x03160000` | 131072 (0x20000) | `0x03160000..0x03180000` | eep_persist |
| 24 | `eep_net_b` | 2 | `0x03180000` | 131072 (0x20000) | `0x03180000..0x031a0000` | eep_persist |
| 25 | `wifi_info` | 2 | `0x031a0000` | 131072 (0x20000) | `0x031a0000..0x031c0000` | eep_persist |
| 26 | `nfc_info` | 2 | `0x031c0000` | 131072 (0x20000) | `0x031c0000..0x031e0000` | eep_persist |
| 27 | `zboot` | 3 | `0x031e0000` | 2048 (0x800) | `0x031e0000..0x031e0800` | linux_apu |
| 28 | `dtb` | 3 | `0x031e0800` | 4096 (0x1000) | `0x031e0800..0x031e1800` | linux_apu |
| 29 | `zimage` | 3 | `0x03200000` | 2621440 (0x280000) | `0x03200000..0x03480000` | linux_apu |
| 30 | `rootfs1` | 3 | `0x03480000` | 4194304 (0x400000) | `0x03480000..0x03880000` | linux_apu |
| 31 | `rootfs2` | 3 | `0x03880000` | 12582912 (0xc00000) | `0x03880000..0x04480000` | linux_apu |
| 32 | `apu_boot` | 3 | `0x04480000` | 262144 (0x40000) | `0x04480000..0x044c0000` | linux_apu |
| 33 | `apu_inst` | 3 | `0x044c0000` | 11264 (0x2c00) | `0x044c0000..0x044c2c00` | linux_apu |
| 34 | `usbcharge` | 3 | `0x044e0000` | 131072 (0x20000) | `0x044e0000..0x04500000` | linux_apu |
| 35 | `focus_selec` | 3 | `0x04500000` | 33554432 (0x2000000) | `0x04500000..0x06500000` | linux_apu |

## 2. 与 GX80 的对照（为什么一个地址都不能直接搬）

| 概念 | GX80（v1.2，`repo/developer/sdk/gx80.h`、`fwreloc.py`） | GX9（本表） |
|---|---|---|
| program 基址 | `0x00020000` | `0x00080000` |
| program 装载区间 | `0x20000..0x7dd2c7`（文件尾） | `0x80000..0x9f0000` |
| postboot1 | `0x920000` | `0xc40000` |
| postboot2 | `0xd20000` | `0x1080000` |
| postboot5 | `0x1360000` | `0x1800000` |
| osdover | `0x41000000`（MMIO 区，`emu.py:372`） | **`0x1e00000`** |
| osddata | 无独立段 | `0x2660000..0x2fa0000` |
| Linux APU | 无 | `0x31e0000..0x6500000`（zimage/rootfs/dtb/apu/focus_selec） |
| NOVA.BIN | `0x80c000` | **必须重选** |
| payload | `0x800000` | **必须重选** |
| FAR | `0x7dd300..0x800000` | **必须重选** |
| 硬上界 | `0x910000` | **无意义**（还在 program 里） |

## 3. 为什么原地址不能用（逐条重叠证明）

GX9 `program` = `0x80000..0x9f0000`（`reports/gx9_toc.json` section 3）。

| NOVA 锚点 | 值 | 落在哪个段 | 结论 |
|---|---|---|---|
| NOVA.BIN 基址 | `0x80c000` | program | **冲突** |
| payload 基址 | `0x800000` | program | **冲突** |
| FAR 起点 | `0x7dd300` | program | **冲突** |
| FAR 终点 | `0x800000` | program | **冲突** |
| 硬上界 | `0x910000` | program | **冲突** |
| journal | `0x90a800` | program | **冲突** |
| stub | `0x90ff00` | program | **冲突** |

`FAR 0x7dd300..0x800000` 整段也落在 `program` 内（起点 `0x7dd300 > 0x80000`，终点 `0x800000 < 0x9f0000`）。
所以 `nova.ld:13-16` 的三条 ASSERT 在 GX9 上全部失去意义：它们约束的上界 `0x910000` 本身就在 program 内部。

## 4. 空洞与候选

| 空洞 | 大小 | 相邻段 | 装得下 NOVA? | 说明 |
|---|---|---|---|---|
| `0x00013000..0x00080000` | 446464 (0x6d000) | loader3、program | 否 | hole smaller than the NOVA slot (446464 < 1326335 required) |
| `0x009f0000..0x00c40000` | 2424832 (0x250000) | program、postboot1 | 是 | abuts `program` (0x80000..0x9f0000): this placement trusts that the TOC `size` is the *loaded* size. If it is a compressed size (unknown, see reports/nova-port-spec.md §4.6 U1), the program footprint could be larger and swallow the start of this hole. Must be re-checked against the decrypted program length before building. |
| `0x019c1800..0x019e0000` | 124928 (0x1e800) | dram_sleep、eep_ow_a | 否 | hole smaller than the NOVA slot (124928 < 1326335 required) |
| `0x0313c000..0x03140000` | 16384 (0x4000) | koutei_kao、avchd_info | 否 | hole smaller than the NOVA slot (16384 < 1326335 required) |
| `0x03144000..0x03160000` | 114688 (0x1c000) | avchd_info、eep_net_a | 否 | hole smaller than the NOVA slot (114688 < 1326335 required) |
| `0x031e1800..0x03200000` | 124928 (0x1e800) | dtb、zimage | 否 | hole smaller than the NOVA slot (124928 < 1326335 required) |
| `0x044c2c00..0x044e0000` | 119808 (0x1d400) | apu_inst、usbcharge | 否 | hole smaller than the NOVA slot (119808 < 1326335 required) |

段表最后一个段（`focus_selec`）之后到 4 GiB 是 **未证明区**：TOC 不能说明那里是 DRAM、MMIO 还是没映射，所以 `kit/memplan.py` 不把它当作候选（见 `tail_unproven`）。

## 5. 选定布局与断言

```
FAR       0x009f0000 .. 0x00a12d00    (NOLOAD, 0x22D00 B)
payload   0x00a13000 .. 0x00b09bac    (file 0x00a13000 .. 0x00aa6854)
NOVA.BIN  0x00a1f000 .. 0x00b23000    (_end, test flavour worst case)
journal   0x00b1d800      stub 0x00b1ef00
PC 工具窗 0x00b23000 .. 0x00b33000
空洞      0x009f0000 .. 0x00b33000  余量 1101824 B
```

断言（`kit/memplan.py:build_plan()` 末尾，违反即抛 `MemplanError`）：

- `in_hole` = True
- `nova_fits_journal` = True
- `nova_fits_high` = True
- `payload_image_fits_loader` = True
- `far_below_payload` = True
- `payload_aligned` = True
- 每个 `fits=True` 的候选都逐段检查：不与任何 type=2/3 段的 `load..load+size` 相交，不与 osdover/osddata/eep_persist/linux_apu/focus_selec 相交。

## 6. 低 RAM 与 loader 约定（关键未知）

- 低 RAM 区 `0x0003c000..0x00040000`；`loader_status` `0x0003f000..0x0003f1c0`（`sdk/gx80.h:12` 是 GX80 的位置）。
- 与 GX9 段表的冲突：无（0x13000..0x80000 是空洞）。
- **但这只是段表检查。** GX9 的 loader1-3 只声明到 `0x13000`；`0x3c000..0x40000` 没有任何段声明，不等于 GX9 loader 不用它。`0x3f000` 是 NOVA SD loader v6 自己的装载点（`installer/project/loader/loader_v6_final.json`），GX9 是否有等价的 loader 装载点属于**未知**。走 PC 装载 `NOVA.BIN` 的路线不需要 `0x3f000`；走 SD-boot payload 路线才需要，见 `port/gx9/README.md` 的风险表。

## 7. 未知项 / 风险

- U1: is a section `size` the loaded size or a compressed size? (reports/nova-port-spec.md §4.6, U1)
- U2: does the GX9 loader use 0x3c000..0x40000 / 0x3f000 (loader_status) at all?
- U3: which GX9 sections are actually mapped at NOVA run time (osdover/osddata/Linux APU)?
- U4: is the memory beyond 0x6500000 (end of focus_selec) RAM, MMIO or unmapped?
- [info] abuts `program` (0x80000..0x9f0000): this placement trusts that the TOC `size` is the *loaded* size. If it is a compressed size (unknown, see reports/nova-port-spec.md §4.6 U1), the program footprint could be larger and swallow the start of this hole. Must be re-checked against the decrypted program length before building.
- [info] layout keeps NOVA's *relative* geometry (payload -> +0xC000 NOVA.BIN -> +0xFE800 journal -> +0xFFF00 stub -> +0x104000 hard limit); only the anchor moves. The absolute constants are written into port/gx9/src/nova_gx9_layout.h by port/gx9/gen_gx9_tree.py.
- [spec] T06 brief said the payload image is <= 0x3F000 B; the current build is 0x93854 B (test flavour payload span 0xf6bac). The planner uses the measured value and the loader's 1 MiB limit; passing --payload-max 0x3F000 makes every candidate fail, which is the correct fail-closed answer until the tree is slimmed or the number is corrected.

## 8. 复现

```bash
cd nova-gx9 && PYTHONIOENCODING=utf-8 python kit/memplan.py
python tests/test_memplan.py
```

