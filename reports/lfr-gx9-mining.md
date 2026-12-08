# LFR GX9 公开研究榨取报告

> 对应锚点表：`out/lfr_anchors.tsv`（163 条，UTF-8/Tab，机器可读；本文件是它的说明与总表）
> 研究对象：`flickering-star/lumix-firmware-research` 里所有与 GX9 有关的地址/偏移/函数名/策略位/路径串
> 校验基线：我们自己的 GX9 V15 明文（`out/gx9_dec/`，program 基址 **0x03E80000**）+ `out/ghidra/gx9_b3e8/functions.json`
> 结论一句话：**163 条里 73 条 verified、85 条 partial、5 条 refuted**；能直接当匹配种子的是 59 个代码地址（58 在镜像内 + 1 条服务别名）+ 8 个数据地址 + 5 个字符串 + 1 个策略位。

---

## 0. 先看这个：三条会改变用法的结论

1. **版本陷阱是真的。** 我们的明文是 **1.5**；LFR 的 `gx9-lumimod-reference.md` 明说它的地址来自 **1.5** 组件 —— 那 10 条全部精确命中（4 个文件 API 直接命中 Ghidra 函数入口并带大小，6 个 EGL/VG 在 postboot1 里是合法 Thumb 入口且有 1–5 条 BL 入边）。而 updater/认证/policy/USB 那几篇明说是 **1.4** 的 program / postboot5 —— 其中 19 条代码地址不是 1.5 的精确入口：**11 条是 +2..+6 或 -0x10 的入口漂移**，8 条本来就落在函数内部/指针槽；另有 2 条数据整体搬家（公钥描述符）。**同一张表里混着两个版本的地址，用之前必须先看本报告 §5.2。**
2. **被证伪的 5 条里有 2 条是同一个大事：1.5 把 P-256 公钥描述符搬了。** 文档的 1.4 描述符 `0x04622bac`→点 `0x04622b6a` 在我们镜像里对不上；但我们在 **`0x04622c40` → `0x04622baa`** 找到 `(64, 0x04622baa)`，其 64 字节公钥的 SHA-256 与文档给的 `9f1c0f68…` **逐位相同**。也就是说：公钥本身 1.4→1.5 没变，只是地址挪了；我们的明文现在有确定的验签材料地址。
3. **Linux/APU 那 41 条一条都不要用。** 包括被反复提到的 **26,938 个内核符号** —— 它们属于 Linux 3.18.18 内核（APU 侧），不在任何 ThreadX 镜像里，**对 NOVA（ThreadX 侧）不适用**，详见 §5.5。

---

## 1. 材料：两份副本其实一模一样

任务里说的 `nova-work/lfr/` **不存在**。本地能找到的第二份是压缩包 `nova-work/flickering-star_lumix-firmware-research.tar.gz`（11,100,591 B，解包根目录同为 `lumix-firmware-research-main/`）。

逐文件比对（`docs/*`、`tools/gx9_*`、`evidence/gx9-*`）：

| 比对范围 | 结果 |
|---|---|
| 文件数 | 120 |
| 字节完全相同的 | **120 / 120** |
| 有差异的 | 0 |

**结论：两份是同一次快照（至少 GX9 相关文件零差异），"较旧副本"的假设不成立；本报告所有 `文件:行号` 对两份都成立。** 下文行号都指 `nova-work/lumix-firmware-research-main/…`。

### 1.1 我们的校验基线（全部现算）

| 文件 | 链接基址 | 大小 | SHA-256(前 16) | 与 LFR 文档钉的哈希 |
|---|---|---|---|---|
| `03_program.bin` | `0x03E80000` | `0x970000` (9,895,936) | `72f1c9063ed462c6` | 1.4 是 `1ea24a84…`（1.5 已改，正常） |
| `05_postboot1.bin` | `0x047F0000` | `0x440000` | `d1e333a7aed0102f` | 1.4 是 `76e071e6…`（1.5 已改） |
| `06_postboot2.bin` | `0x04C30000` | `0x740000` | `2231b4b8fe65dd4b` | 1.5 已改 |
| `07_postboot3.bin` | `0x05370000` | `0x20000` | `16098771484d4724` | **与 1.4 逐字节相同** ✓ |
| `08_postboot4.bin` | `0x05390000` | `0x20000` | `264611c5428258bd` | 1.4/1.5 相同 |
| `09_postboot5.bin` | `0x053B0000` | `0x1C0000` | `e22cf5f4f34c340b` | 1.4 是 `ea085c95…`（1.5 已改） |

基址是算出来的、不是抄的：`program` 长 `0x970000`，`0x03E80000+0x970000 = 0x047F0000` = `postboot1` 的服务地址 `0x847F0000` 减 `0x80000000`；同理 `0x047F0000+0x440000=0x04C30000`，`+0x740000=0x05370000`，`+0x20000=0x05390000`，`+0x20000=0x053B0000`，`+0x1C0000=0x05570000` —— 五段首尾相接，和文档给的五个服务地址逐一对上。

---

## 2. 判据：什么算 verified / partial / refuted

| 状态 | 判据（全部基于本仓库明文现算） | 数量 |
|---|---|---|
| **verified** | ① `program` 内：地址（清 Thumb 位后）**命中 Ghidra 函数入口**；或文档明示是"检查点/函数内地址"且该处指令合法。② `postboot1/5` 内（Ghidra 表只覆盖 program）：capstone 连续解码合法 **且** 首指令是 prologue，或前驱是函数终结（`pop{..pc}`/`bx lr`/`b`/`bl`），或该地址在 BL 目标集合里。③ 字符串：该地址字节与文档字面串逐字节相同。④ 数据/策略：结构、哈希或逐字节比对成立。 | 73 |
| **partial** | 地址在镜像内但**不是精确入口/值不可判**（19 代码 + 3 数据）；或地址是 **RAM/服务/flash 虚拟地址**（22，任何镜像都不覆盖）；或地址属 **Linux/APU 侧**（41，ThreadX 明文里根本没有）。 | 85 |
| **refuted** | 该地址处**不是文档声称的东西**（数据、乱码、值不符）。 | 5 |

补充说明：

- `out/ghidra/gx9_b3e8/functions.json` 只对 `03_program.bin` 建了表（21,971 个函数，base `0x03E80000`）。`out/ghidra/gx9/functions.json` 是同一文件错用 base `0x04000000` 的副本，没有用它。
- postboot1/5 没有 Ghidra 表，所以这两段的 verified 是"解码合法 + 入口特征 + 入边 BL"三重证据，证据列里写清楚"无 Ghidra 表项"，没有冒充函数表命中。
- 文档里的 Thumb 入口常写成奇数（`0x0409a0a5`），本表地址列原样保留文档写法；判定时按 `addr & ~1` 解码，证据里注明。
- TSV 字段：`addr`(文档地址/推导地址) · `name`(用途) · `kind`(code/data/string/policy) · `source_file:line`(出处) · `verified`(三态) · `evidence`(我们的实测证据)。
- 有 8 行的 `addr` 是我们**推导**出来的（`program+0x7c`、`program+0x8d022c`、`0x04622c40` 等），这类行的 `文件:行号` 指向文档里给出对应偏移/串/基址的那一行，不是字面出现该地址的一行；证据列都写明了推导关系。

---

## 3. 总表

### 3.1 verified（73 = 59 代码 + 8 数据 + 5 字符串 + 1 策略位）

| addr | name | kind | src | ev |
|---|---|---|---|---|
| `0x03e80000` | program_entry_arm_ldr_pc | code | docs/gx9-update-authentication.md:43 | program+0x0; Ghidra ENTRY nova_arm_3e80000(4B); ARM 首指令 ldr pc, [pc, #0x74] |
| `0x04327cb4` | boot_literal_target_actual | code | docs/gx9-firmware-decryption.md:14 | program+0x4a7cb4; Ghidra ENTRY thunk_FUN_04327ec8(4B); ARM 首指令 b #0x4327ec8；ARM 分支 thunk：b 0x04327ec8；boot 字面量指向此处 |
| `0x04327c00` | candidate_service_alias_arm_code | code | docs/gx9-firmware-decryption.md:15 | program+0x4a7c00；ARM 首指令 subs r2, r2, #8；服务 0x84327c00 对应镜像 0x04327c00；ARM 代码落在 FUN_04327b5c 内部，非入口 |
| `0x03e80094` | startup_scatter_init_entry | code | tools/gx9_update_route_verify.py:260 | program+0x94; Ghidra ENTRY nova_thumb_3e80094(44B); Thumb 首指令 adr r0, #0x28 |
| `0x03e800c8` | scatter_copy_helper | code | tools/gx9_update_route_verify.py:226 | program+0xc8; 不在 Ghidra 函数表; Thumb 首指令 subs r2, #0x10；scatter 表 0x10c/0x11c/0x12c/0x13c 直接存该指针 → 入口(叶子拷贝循环,无 prologue) |
| `0x03e800e4` | scatter_zero_helper | code | tools/gx9_update_route_verify.py:226 | program+0xe4; 不在 Ghidra 函数表; Thumb 首指令 movs r3, #0；scatter 表 0x14c/0x15c 直接存该指针 → 入口(叶子清零循环) |
| `0x03f7bf94` | sd_update_selection_entry | code | docs/gx9-sd-update-route.md:16 | program+0xfbf94; Ghidra ENTRY FUN_03f7bf94(346B); Thumb 首指令 push {r4, r5, r6, r7, lr}; prologue+前驱为函数终结+BL 调用目标 |
| `0x03f7c110` | fmt_a_upd | string | docs/gx9-sd-update-route.md:18 | program+0xfc110 命中字面串 "a:\%s.upd"（9 B） |
| `0x03f7c11c` | fmt_a_e_upd | string | docs/gx9-sd-update-route.md:18 | program+0xfc11c 命中字面串 "a:\%se.upd"（10 B） |
| `0x03f7c0e0` | cleanup_checkpoint | code | docs/gx9-sd-update-route.md:32 | program+0xfc0e0; Ghidra 函数内 FUN_03f7bf94+0x14c; Thumb 首指令 ldr r0, [sp, #0xb0]; 前驱为函数终结；文档明示为“无文件清理检查点”，位于 FUN_03f7bf9… |
| `0x03f7901e` | sd_caller_entry | code | docs/gx9-sd-update-route.md:48 | program+0xf901e; Ghidra ENTRY FUN_03f7901e(142B); Thumb 首指令 push {r4, r5, r6, lr}; prologue+前驱为函数终结+BL 调用目标；第一条 bl 目标… |
| `0x03f7905e` | call_to_selection | code | docs/gx9-sd-update-route.md:48 | program+0xf905e; Ghidra 函数内 FUN_03f7901e+0x40; Thumb 首指令 bl #0x3f7bf94; 前驱为函数终结；调用目标核对 0x3f7bf94 |
| `0x040d4e94` | task_control | code | tools/gx9_sd_update_route_verify.py:73 | program+0x254e94; Ghidra ENTRY FUN_040d4e94(294B); Thumb 首指令 push.w {r4, r5, r6, r7, r8, sb, sl, lr}; prologue+前驱为函数终… |
| `0x03f7bfc6` | sd_idle_loop | code | tools/gx9_sd_update_route_verify.py:76 | program+0xfbfc6; Ghidra 函数内 FUN_03f7bf94+0x32; Thumb 首指令 strb.w r5, [sp, #0xb4]；文档明示为 idle 循环落点，位于 FUN_03f7bf94 内部 |
| `0x040e5a38` | file_exists_check | code | tools/gx9_sd_update_route_verify.py:78 | program+0x265a38; Ghidra ENTRY FUN_040e5a38(106B); Thumb 首指令 push {r4, lr}; prologue+BL 调用目标 |
| `0x041ffdba` | sd_forbidden_flash_path_2 | code | tools/gx9_sd_update_route_verify.py:81 | program+0x37fdba; Ghidra 函数内 FUN_041ffd9a+0x20; Thumb 首指令 mov r0, r4; 前驱为函数终结 |
| `0x03fb4154` | nand_controller_entry | code | tools/gx9_policy_persistence_verify.py:100 | program+0x134154; Ghidra ENTRY FUN_03fb4154(294B); Thumb 首指令 push.w {r4, r5, r6, r7, r8, lr}; prologue+BL 调用目标 |
| `0x04014f80` | updater_orchestration | code | docs/gx9-update-authentication.md:48 | program+0x194f80; Ghidra ENTRY FUN_04014f80(1584B); Thumb 首指令 push.w {r0, r1, r4, r5, r6, r7, r8, sb, sl, fp, lr}; pr… |
| `0x04015762` | model_version_format_check | code | docs/gx9-update-authentication.md:49 | program+0x195762; Ghidra ENTRY FUN_04015762(146B); Thumb 首指令 push.w {r4, r5, r6, r7, r8, sb, sl, lr}; prologue+前驱为函数终… |
| `0x040271e4` | aes_key_supplier | code | docs/gx9-update-authentication.md:50 | program+0x1a71e4; Ghidra ENTRY FUN_040271e4(42B); Thumb 首指令 push {r4, r5, r6, lr}; prologue+前驱为函数终结+BL 调用目标 |
| `0x04027a9e` | ref_descriptor_setter | code | docs/gx9-update-authentication.md:51 | program+0x1a7a9e; Ghidra ENTRY FUN_04027a9e(12B); Thumb 首指令 str r1, [r0, #0x64]; BL 调用目标 |
| `0x04622c40` | validation_ref_descriptor_15 | data | docs/gx9-update-authentication.md:51 | 1.5 描述符(0x04622c40)=(64, 0x4622baa)；指向点的 sha256=9f1c0f68e2bad2b2… |
| `0x04622baa` | p256_public_point_15 | data | docs/gx9-update-authentication.md:52 | 1.5 点 0x04622baa 的 64 B sha256=9f1c0f68e2bad2b265fae5b36d625bf9bc0a9e6c49302542fa4a1815730829d1（与文档 POINT_SHA 完全一致） |
| `0x04027830` | call_sha256 | code | docs/gx9-update-authentication.md:53 | program+0x1a7830; 不在 Ghidra 函数表; Thumb 首指令 bl #0x402ca74；调用目标核对 0x402ca74 |
| `0x0402ca74` | sha256_wrapper | code | docs/gx9-update-authentication.md:53 | program+0x1aca74; Ghidra ENTRY FUN_0402ca74(46B); Thumb 首指令 push {r4, lr}; prologue+前驱为函数终结+BL 调用目标 |
| `0x0402784a` | call_signature | code | docs/gx9-update-authentication.md:54 | program+0x1a784a; 不在 Ghidra 函数表; Thumb 首指令 bl #0x402af82；调用目标核对 0x402af82 |
| `0x0402af82` | signature_wrapper | code | docs/gx9-update-authentication.md:54 | program+0x1aaf82; Ghidra ENTRY FUN_0402af82(96B); Thumb 首指令 push {r4, r5, r6, lr}; prologue+前驱为函数终结+BL 调用目标 |
| `0x0402afd2` | call_ec_verifier | code | docs/gx9-update-authentication.md:55 | program+0x1aafd2; Ghidra 函数内 FUN_0402af82+0x50; Thumb 首指令 bl #0x402b82a；调用目标核对 0x402b82a |
| `0x0402b82a` | ec_verifier | code | docs/gx9-update-authentication.md:55 | program+0x1ab82a; Ghidra ENTRY FUN_0402b82a(130B); Thumb 首指令 push {r4, r5, r6, lr}; prologue+BL 调用目标 |
| `0x04027858` | authenticated_checkpoint | code | docs/gx9-update-authentication.md:56 | program+0x1a7858; 不在 Ghidra 函数表; Thumb 首指令 adds r4, #0xe8；文档明示为“认证成功检查点”，本就位于 updater 函数内部 |
| `0x040275da` | hash_signed_extent_fn | code | docs/gx9-update-authentication.md:16 | program+0x1a75da; 不在 Ghidra 函数表; Thumb 首指令 push.w {r0, r1, r4, r5, r6, r7, r8, sb, sl, fp, lr}; prologue |
| `0x03f1801a` | policy_halfword | policy | docs/gx9-update-authentication.md:60 | program+0x9801a = 0（低字节 0，官方 1.5 为 0）；与 eep_fix+0x1801a 一致=True；即 0x03f00000+0x1801a |
| `0x03f18000` | policy_block_1k | data | docs/gx9-postflash-policy.md:37 | program+0x98000 的 1 KiB == 14_eep_fix.bin+0x18000: True；policy 0x0000 位于块内 +0x1a |
| `0x03ea0000` | eep_ow_a_shadow | data | docs/gx9-flashing-research.md:45 | program+0x20000 的 131072 B 与 11_eep_ow_a.bin 逐字节相同: True（sha 8c58aa21b619f18c…） |
| `0x03ec0000` | eep_ow_b_shadow | data | docs/gx9-flashing-research.md:46 | program+0x40000 的 131072 B 与 12_eep_ow_b.bin 逐字节相同: True（sha 8c58aa21b619f18c…） |
| `0x03ee0000` | eep_adj_shadow | data | docs/gx9-flashing-research.md:47 | program+0x60000 的 131072 B 与 13_eep_adj.bin 逐字节相同: True（sha cedb2e701aec70de…） |
| `0x03f00000` | eep_fix_shadow | data | docs/gx9-flashing-research.md:48 | program+0x80000 的 131072 B 与 14_eep_fix.bin 逐字节相同: True（sha e1a6a8d65902cdc8…） |
| `0x04015370` | fixed_bank_preprocess | code | docs/gx9-flashing-research.md:61 | program+0x195370; Ghidra 函数内 FUN_04014f80+0x3f0; Thumb 首指令 ldr r0, [sp] |
| `0x040153f0` | fixed_bank_preprocess_stop | code | docs/gx9-flashing-research.md:61 | program+0x1953f0; Ghidra 函数内 FUN_04014f80+0x470; Thumb 首指令 adds r6, r6, #1; 前驱为函数终结 |
| `0x0401555a` | sector_offset_conversion | code | docs/gx9-flashing-research.md:69 | program+0x19555a; Ghidra 函数内 FUN_04014f80+0x5da; Thumb 首指令 ldr r0, [sp, #0x150]; 前驱为函数终结 |
| `0x04015568` | transfer_result_check | code | tools/gx9_policy_persistence_verify.py:145 | program+0x195568; Ghidra 函数内 FUN_04014f80+0x5e8; Thumb 首指令 cbz r0, #0x4015572; 前驱为函数终结 |
| `0x03f1c404` | conditional_block_read_selector | data | tools/gx9_usb_native_verify.py:131 | program+0xf1c404 = 1（1 = 默认条件块读选择子；0x3e 走另一处理器 0x053fb844） |
| `0x0402bfe8` | crc32_helper | code | tools/gx9_update_auth_verify.py:239 | program+0x1abfe8; Ghidra ENTRY FUN_0402bfe8(44B); Thumb 首指令 push {r4, r5, lr}; prologue+前驱为函数终结+BL 调用目标；叶子 getter(ldr… |
| `0x0407e54e` | usbmnt_helper | code | tools/gx9_usb_native_verify.py:351 | program+0x1fe54e; Ghidra ENTRY FUN_0407e54e(14B); Thumb 首指令 ldr r1, [pc, #0x2c]; 前驱为函数终结+BL 调用目标 |
| `0x0475022c` | threadx_version_string | string | docs/gx9-firmware-decryption.md:25 | program+0x8d022c 命中字面串 "ThreadX SMP/Cortex-A7/RVDS Version G5.6.1.5.1 / v2.0rel2.6"（58 B） |
| `0x04077110` | model_id_MC282_table | string | docs/gx9-firmware-decryption.md:44 | program+0x1f7110 命中字面串 "MC282"（5 B）；同处还可见指针 0x0443f0b4/0x0443f084 |
| `0x041b6170` | model_tag_literal_MC282 | string | docs/gx9-sd-update-route.md:16 | program+0x336170 命中字面串 "MC282"（5 B）；由 FUN_041b612c 的 ldr 字面量引用 |
| `0x047f6d9d` | eglGetDisplay | code | docs/gx9-lumimod-reference.md:35 | postboot1+0x6d9c; 无 Ghidra 表项; Thumb 首指令 push {r4, r5, r6, lr}; prologue+前驱为函数终结+BL 调用目标; 奇数地址按 Thumb 位解码(0x47f6d9c) |
| `0x047f73c7` | eglChooseConfig | code | docs/gx9-lumimod-reference.md:36 | postboot1+0x73c6; 无 Ghidra 表项; Thumb 首指令 push.w {r0, r1, r2, r3, r4, r5, r6, r7, r8, sb, sl, fp, lr}; prologue+前驱为函数终… |
| `0x047f9ce7` | eglSwapBuffers | code | docs/gx9-lumimod-reference.md:37 | postboot1+0x9ce6; 无 Ghidra 表项; Thumb 首指令 push.w {r4, r5, r6, r7, r8, lr}; prologue+前驱为函数终结+BL 调用目标; 奇数地址按 Thumb 位解码(0… |
| `0x047fa36f` | eglQueryFrameDMP | code | docs/gx9-lumimod-reference.md:38 | postboot1+0xa36e; 无 Ghidra 表项; Thumb 首指令 push.w {r4, r5, r6, r7, r8, lr}; prologue+BL 调用目标; 奇数地址按 Thumb 位解码(0x47fa36e) |
| `0x048d5581` | vgDrawPathDataDMP | code | docs/gx9-lumimod-reference.md:39 | postboot1+0xe5580; 无 Ghidra 表项; Thumb 首指令 push.w {r0, r1, r2, r3, r4, r5, r6, r7, r8, sb, sl, fp, lr}; prologue+BL 调用… |
| `0x048d568f` | vgCreateImageStandardDataDMP | code | docs/gx9-lumimod-reference.md:40 | postboot1+0xe568e; 无 Ghidra 表项; Thumb 首指令 push.w {r4, r5, r6, r7, r8, sb, lr}; prologue+BL 调用目标; 奇数地址按 Thumb 位解码(0x48… |
| `0x040ebb49` | path_parse | code | docs/gx9-lumimod-reference.md:80 | program+0x26bb48; Ghidra ENTRY FUN_040ebb48(80B); Thumb 首指令 push {r4, r5, r6, lr}; prologue+前驱为函数终结+BL 调用目标; 奇数地址按 Th… |
| `0x0409a0a5` | file_open | code | docs/gx9-lumimod-reference.md:81 | program+0x21a0a4; Ghidra ENTRY FUN_0409a0a4(402B); Thumb 首指令 push.w {r0, r1, r2, r3, r4, r5, r6, r7, r8, sb, sl, fp, … |
| `0x03fef621` | file_read | code | docs/gx9-lumimod-reference.md:82 | program+0x16f620; Ghidra ENTRY FUN_03fef620(220B); Thumb 首指令 push.w {r0, r1, r2, r3, r4, r5, r6, r7, r8, sb, sl, fp, … |
| `0x04098137` | file_close | code | docs/gx9-lumimod-reference.md:83 | program+0x218136; Ghidra ENTRY FUN_04098136(318B); Thumb 首指令 push.w {r0, r1, r4, r5, r6, r7, r8, sb, sl, fp, lr}; pro… |
| `0x054015a0` | usb_descriptor_builder | code | docs/gx9-usb-native-protocol.md:28 | postboot5+0x515a0; 无 Ghidra 表项; Thumb 首指令 push.w {r0, r1, r2, r3, r4, r5, r6, r7, r8, sb, sl, fp, lr}; prologue+前驱为函数… |
| `0x053fbd16` | usb_first_dispatcher | code | docs/gx9-usb-native-protocol.md:40 | postboot5+0x4bd16; 无 Ghidra 表项; Thumb 首指令 ldr r1, [pc, #0x318]; 前驱为函数终结+BL 调用目标 |
| `0x053fbaf4` | usb_handler_34_word_write | code | docs/gx9-usb-native-protocol.md:51 | postboot5+0x4baf4; 无 Ghidra 表项; Thumb 首指令 push.w {r4, r5, r6, r7, r8, lr}; prologue |
| `0x053fb9b6` | usb_handler_35_word_read | code | docs/gx9-usb-native-protocol.md:52 | postboot5+0x4b9b6; 无 Ghidra 表项; Thumb 首指令 push {r4, r5, r6, r7, lr}; prologue+前驱为函数终结 |
| `0x053fba3e` | usb_handler_38_bank_read | code | docs/gx9-usb-native-protocol.md:53 | postboot5+0x4ba3e; 无 Ghidra 表项; Thumb 首指令 push {r4, r5, r6, r7, lr}; prologue |
| `0x053fa8d0` | usb_handler_3a_areas | code | docs/gx9-usb-native-protocol.md:54 | postboot5+0x4a8d0; 无 Ghidra 表项; Thumb 首指令 push.w {r0, r4, r5, r6, r7, r8, sb, sl, fp, lr}; prologue+前驱为函数终结 |
| `0x053fb4e0` | usb_handler_9b_halfword_read | code | docs/gx9-usb-native-protocol.md:55 | postboot5+0x4b4e0; 无 Ghidra 表项; Thumb 首指令 ldr r1, [pc, #0x2dc]; 前驱为函数终结 |
| `0x053fb4ae` | usb_handler_9c_halfword_write | code | docs/gx9-usb-native-protocol.md:56 | postboot5+0x4b4ae; 无 Ghidra 表项; Thumb 首指令 ldr r2, [pc, #0x310]; 前驱为函数终结 |
| `0x053fbf22` | usb_frame_size_lookup | code | docs/gx9-usb-native-protocol.md:94 | postboot5+0x4bf22; 无 Ghidra 表项; Thumb 首指令 cmp r0, #4; 前驱为函数终结+BL 调用目标 |
| `0x053f8076` | usb_receive_wrapper | code | docs/gx9-usb-native-protocol.md:111 | postboot5+0x48076; 无 Ghidra 表项; Thumb 首指令 push {r2, r3, r4, r5, r6, lr}; prologue+BL 调用目标 |
| `0x053faa50` | usb_handler_48 | code | tools/gx9_usb_native_verify.py:291 | postboot5+0x4aa50; 无 Ghidra 表项; Thumb 首指令 push {r4, r5, r6, r7, lr}; prologue |
| `0x053fa9e4` | usb_handler_4a | code | tools/gx9_usb_native_verify.py:292 | postboot5+0x4a9e4; 无 Ghidra 表项; Thumb 首指令 ldr r2, [pc, #0x3e8]; 前驱为函数终结 |
| `0x053fb844` | usb_alt_handler_3e | code | tools/gx9_usb_native_verify.py:139 | postboot5+0x4b844; 无 Ghidra 表项; Thumb 首指令 push {r4, r5, r6, lr}; prologue |
| `0x053f77b6` | usb_callback_slots_init | code | tools/gx9_usb_native_verify.py:352 | postboot5+0x477b6; 无 Ghidra 表项; Thumb 首指令 ldr r0, [pc, #0x19c]; 前驱为函数终结+BL 调用目标 |
| `0x053fbeec` | dispatch_stop_boundary | code | tools/gx9_usb_native_verify.py:64 | postboot5+0x4beec; 无 Ghidra 表项; Thumb 首指令 bx lr; 前驱为函数终结；文档工具的 dispatch 停止边界，本镜像恰为 bx lr |
| `0x84327c00` | candidate_runtime_alias | code | docs/gx9-firmware-decryption.md:15 | 服务 0x84327c00 → 镜像 0x4327c00（program+0x4a7c00）；ARM 首指令 subs r2, r2, #8； |

### 3.2 partial —— 地址在镜像内，但不是 1.5 的精确入口/值（22 = 19 代码 + 3 数据）

这些**不是错**，是 1.4→1.5 的漂移或"函数内地址"；每行的证据都给出 1.5 的真实入口或实测值。

| addr | name | kind | src | ev |
|---|---|---|---|---|
| `0x04319790` | threadx_continuation | code | tools/gx9_update_route_verify.py:242 | program+0x499790; Ghidra 函数内 FUN_04319708+0x88; Thumb 首指令 beq.w #0x42e1938；可解码但非函数入口 |
| `0x041b6128` | model_tag_ctor_MC282 | code | docs/gx9-sd-update-route.md:16 | program+0x336128; 不在 Ghidra 函数表; Thumb 首指令 add sp, #0x100；1.5 入口 0x041b612c；0x041b6118..0x041b6128 是指针表(含 ADC 指针 0x06… |
| `0x041afaec` | filename_formatter | code | docs/gx9-sd-update-route.md:17 | program+0x32faec; 不在 Ghidra 函数表; Thumb 首指令 movs r0, r0；可解码但非函数入口 |
| `0x041b5de2` | decoded_key_predicate | code | docs/gx9-sd-update-route.md:49 | program+0x335de2; Ghidra 函数内 FUN_041b5dce+0x14; Thumb 首指令 movs r0, #1; 前驱为函数终结；0x041b5de2 是 FUN_041b5dce 内第二返回块；1.5 谓… |
| `0x041e7e3c` | media_gpio_predicate | code | docs/gx9-sd-update-route.md:50 | program+0x367e3c; 不在 Ghidra 函数表; Thumb 首指令 cpsie i；1.5 入口 0x041e7e40(+4)；此地址为 cpsie i; bx lr 尾声 |
| `0x041b60f4` | key_converter_0 | code | tools/gx9_sd_update_route_verify.py:119 | program+0x3360f4; 不在 Ghidra 函数表; Thumb 首指令 stm r5!, {r0, r1, r2, r3}；可解码但非函数入口 |
| `0x041b579e` | key_converter_1 | code | tools/gx9_sd_update_route_verify.py:120 | program+0x33579e; Ghidra 函数内 FUN_041b5758+0x46; Thumb 首指令 ldr r0, [r1, #4]；可解码但非函数入口 |
| `0x041b582c` | key_converter_2 | code | tools/gx9_sd_update_route_verify.py:121 | program+0x33582c; Ghidra 函数内 FUN_041b57e2+0x4a; Thumb 首指令 movs r0, r0；可解码但非函数入口 |
| `0x03f191ae` | calib_center_0 | data | tools/gx9_sd_update_route_verify.py:134 | program+0xf191ae 半字 = 0x0（用作转换器输入中心；文档未给期望值） |
| `0x03f191b0` | calib_center_2 | data | tools/gx9_sd_update_route_verify.py:135 | program+0xf191b0 半字 = 0xb8；同表指针 0x0621933c 在 program+0x336120 出现（+0x1e=0x0621935a） |
| `0x0412c6da` | led_or_task_helper_2 | code | tools/gx9_sd_update_route_verify.py:75 | program+0x2ac6da; Ghidra 函数内 FUN_0412c6c4+0x16; Thumb 首指令 movs r0, #0; 前驱为函数终结；1.5 该处为 movs r0,#0; pop 返回块，下一函数入口 0x0… |
| `0x04179d02` | sd_helper_04179d02 | code | tools/gx9_sd_update_route_verify.py:77 | program+0x2f9d02; Ghidra 函数内 FUN_04179c5a+0xa8; Thumb 首指令 mov r0, r5; 前驱为函数终结；1.5 该处为 mov r0,r5; b 尾部，下一函数入口 0x04179d… |
| `0x041ffff0` | sd_forbidden_flash_path | code | tools/gx9_sd_update_route_verify.py:80 | program+0x37fff0; Ghidra 函数内 FUN_041fffa4+0x4c; Thumb 首指令 mov r0, r4; 前驱为函数终结；1.5 该处为 mov r0,r4; pop 尾部，下一函数入口 0x041f… |
| `0x041ffd96` | sector_write_wrapper | code | tools/gx9_update_route_verify.py:210 | program+0x37fd96; Ghidra 函数内 FUN_041ffd2c+0x6a; Thumb 首指令 mov r0, r4; 前驱为函数终结；1.5 实际入口 0x041ffd9a(push)；0x041ffd96 是前… |
| `0x0426ad4e` | fixed_bank_loader | code | docs/gx9-flashing-research.md:54 | program+0x3ead4e; 不在 Ghidra 函数表; Thumb 首指令 bl #0x41ff86c; 前驱为函数终结；1.5 中落在 FUN_0426ad3e 内部(+0x10)，非入口；1.5 入口 0x0426ad3e |
| `0x041ffeca` | flash_byte_read_wrapper | code | docs/gx9-flashing-research.md:56 | program+0x37feca; Ghidra 函数内 FUN_041ffdbe+0x10c; Thumb 首指令 movs r0, #0；1.5 实际入口 0x041ffece(push.w)；0x041ffeca 是前一函数尾 … |
| `0x0402773e` | progress_sizing_loop | code | tools/gx9_update_auth_verify.py:239 | program+0x1a773e; 不在 Ghidra 函数表; Thumb 首指令 ldr r3, [sp, #0x44]；可解码但非函数入口 |
| `0x041f9164` | usbmnt_msg_allocate | code | tools/gx9_usb_native_verify.py:350 | program+0x379164; Ghidra 函数内 FUN_041f9144+0x20; Thumb 首指令 pop {r4, pc}；1.5 该处为 pop {r4,pc}；下一函数入口 0x041f9168 |
| `0x0421acec` | system_queue_send | code | tools/gx9_usb_native_verify.py:350 | program+0x39acec; 不在 Ghidra 函数表; Thumb 首指令 cbz r0, #0x421acf0; 前驱为函数终结；1.5 该处为 mov r0,r4; pop 尾部，下一函数入口 0x0421acf2(+6) |
| `0x042606ae` | usb_callback_register | code | docs/gx9-usb-native-protocol.md:112 | program+0x3e06ae; Ghidra 函数内 FUN_042606aa+0x4; Thumb 首指令 bx lr；1.5 该处为前一函数 bx lr；下一函数入口 0x042606b0 |
| `0x0425ffcc` | usb_main_callback | code | docs/gx9-usb-native-protocol.md:113 | program+0x3dffcc; 不在 Ghidra 函数表; Thumb 首指令 ldr r4, [pc, #0x220]；回调指针形式(注册值 0x0425ffcd)，无 BL 引用，靠指针调用 |
| `0x04750284` | aes_key_16B | data | docs/gx9-firmware-decryption.md:31 | program+0x8d0284(=服务 0x84750284) 16 B = 00000000000000000000000000000000；官方包全 0，key 只在 RAM 捕获；偏移与 0x05ed1c28 运行时指针自洽 |

### 3.3 partial —— RAM / 服务 / flash 虚拟地址（22，无镜像可验）

只能靠实机或仿真器验证；表里只记录"拼接关系"（偏移换算、与镜像常量的互证）。

| addr | name | src | ev |
|---|---|---|---|
| `0x0621935a` | adc_halfwords_ram | docs/gx9-sd-update-route.md:57 | ADC 原始半字：0x0621933c+0x1e；0x0621933c 作为指针字面量出现在 program+0x336120；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x05ed1c28` | aes_key_runtime_dest | docs/gx9-update-authentication.md:59 | RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x03ea4000` | a_bank_control_word | tools/gx9_usb_native_verify.py:171 | 官方 1.5 镜像此处 = 0000；实测 f2b0 只在机主 RAM 捕获里，不在 UPD 明文 |
| `0x089b86d0` | usb_service_block | tools/gx9_usb_native_verify.py:30 | USB 服务控制块(service+8 存 opcode)；postboot5 的 0x089b4000 区由 +0x81c14 拷入；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x08aa7b68` | usb_status_block | tools/gx9_usb_native_verify.py:30 | USB 服务状态块；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x089b4000` | usb_code_copy_area | tools/gx9_usb_native_verify.py:45 | RAM 服务码拷贝区：postboot5+0x81c14 起的 0x493c 字节被 scatter 拷到此处(表项 0x130)；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x08aa70dc` | usb_callback_slot | tools/gx9_usb_native_verify.py:354 | 主回调槽：注册后应等于 0x0425ffcd；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x193d6800` | service_bank_buffer | docs/gx9-usb-native-protocol.md:68 | 0x38 整库读缓冲(128 KiB)；工具 map 0x193d6000 起 0x22000；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x40e00000` | flash_driver_virtual_base | docs/gx9-flashing-research.md:55 | flash 驱动虚拟基址，对应 512B 扇区 0x7000 起 256 扇区 = 128 KiB；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x40de0000` | flash_driver_area20_base | tools/gx9_usb_native_verify.py:234 | area 0x20 的零长度读虚拟地址(=0x40e00000-0x20000)；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x01a40000` | au_record_destination | docs/gx9-flashing-research.md:68 | AU 记录目标：0x1a40000-0xc40000=0xe00000 → /512 = 0x7000 扇区；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0xc40000` | storage_boundary | docs/gx9-flashing-research.md:69 | 存储边界，用于把 0x1a40000 换算成 0xe00000 逻辑偏移；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x7000` | first_fix_bank_sector | docs/gx9-flashing-research.md:70 | 固定设置库首扇区；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x05570000` | arm_image_end | docs/gx9-firmware-decryption.md:74 | ARM 主镜像末尾 = 0x053b0000+0x1c0000(postboot5 末)；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x80000000` | loader3_service_start | docs/gx9-firmware-decryption.md:62 | loader3 装载服务地址；我们的 02_loader3.bin sha 与文档 1.4 值不同(1.5 已改)；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x83e80000` | program_service_start | docs/gx9-firmware-decryption.md:13 | program 的服务地址别名；0x83e80000-0x03e80000=0x80000000，与全表一致；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x83e70000` | early_identity_table_0 | docs/gx9-memory-reads.md:123 | 启动代码构造的 4 张恒等映射表之一(TTBR0 用第一张)，运行时写入，不在 UPD 组件内；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x83e74000` | early_identity_table_1 | docs/gx9-memory-reads.md:124 | 第 2 张恒等映射表；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x83e78000` | early_identity_table_2 | docs/gx9-memory-reads.md:124 | 第 3 张恒等映射表；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x83e7c000` | early_identity_table_3 | docs/gx9-memory-reads.md:124 | 第 4 张恒等映射表；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x7f093080` | mmio_gate_halfword | docs/gx9-sd-update-route.md:49 | MMIO 门控半字(bit5 清零)；不是可执行地址；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |
| `0x40000000` | legacy_program_base_froze | docs/gx9-usb-service.md:53 | 旧机型推测程序基址；GX9 实测会死机，禁止再试；RAM/服务/flash 驱动地址，不在任何已解密镜像内，只能在实机验证 |

### 3.4 partial —— Linux/APU 侧（41，对 NOVA 不适用）

| addr | name | kind | src | ev |
|---|---|---|---|---|
| `0x80120000` | zboot_service_start | data | docs/gx9-recovered-components.md:23 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x822ff000` | dtb_service_start | data | docs/gx9-recovered-components.md:24 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x83100000` | rootfs1_service_start | data | docs/gx9-recovered-components.md:25 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x83500000` | rootfs2_service_start | data | docs/gx9-recovered-components.md:26 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x80208000` | linux_code_block | data | docs/gx9-memory-reads.md:51 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x80204000` | linux_first_level_table | data | docs/gx9-memory-reads.md:112 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x90200000` | linux_phys_ram | data | docs/gx9-recovered-components.md:63 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x922ff000` | zboot_core3_r2 | data | docs/gx9-recovered-components.md:55 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x92300000` | zboot_core3_entry | data | docs/gx9-recovered-components.md:55 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x7f053000` | pl011_uart3 | data | docs/gx9-recovered-components.md:71 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0xb4000000` | legacy_gh2_ram_base | data | docs/gx9-memory-reads.md:24 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x70001c00` | bootstrap_control_storage | data | docs/gx9-memory-reads.md:66 | Linux/APU 侧；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA 不适用 |
| `0x2aa68` | psm_event_name_lookup | code | docs/gx9-linux-command.md:21 | Linux/APU 侧（compare event id 0x3c）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；… |
| `0x2b294` | psm_event_name_return | code | docs/gx9-linux-command.md:22 | Linux/APU 侧（NET_EVT_LINUX_CMD string）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文… |
| `0x39e94` | psm_elc_dispatcher | code | docs/gx9-linux-command.md:23 | Linux/APU 侧（ELC test-event dispatcher）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明… |
| `0x39eb0` | psm_elc_event_test | code | docs/gx9-linux-command.md:24 | Linux/APU 侧（tests event 0x3c）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOV… |
| `0x39fdc` | psm_pthread_create_site | data | docs/gx9-linux-command.md:25 | Linux/APU 侧（loads worker 0x398d8）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对… |
| `0x398d8` | psm_command_worker | code | docs/gx9-linux-command.md:26 | Linux/APU 侧（command worker entry）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对… |
| `0x39998` | psm_system_call_1 | code | docs/gx9-linux-command.md:27 | Linux/APU 侧（calls libc system）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NO… |
| `0x399dc` | psm_system_call_2 | code | docs/gx9-linux-command.md:27 | Linux/APU 侧（calls libc system）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NO… |
| `0x111bc` | nwa_icc_forward_loop | code | docs/gx9-linux-command.md:87 | Linux/APU 侧（ICC recv + shm forward）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证… |
| `0x112ec` | nwa_filter_byte | code | docs/gx9-linux-command.md:88 | Linux/APU 侧（filter byte for event>>12）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明… |
| `0x72194` | psm_nwa_socket_record | code | docs/gx9-linux-command.md:89 | Linux/APU 侧（connection record）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NO… |
| `0x4e93c` | psm_socket_connect | code | docs/gx9-linux-command.md:90 | Linux/APU 侧（connect + subscribe）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 … |
| `0x4f598` | psm_filter_row_send | code | docs/gx9-linux-command.md:91 | Linux/APU 侧（18-byte filter row）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 N… |
| `0x4e80c` | psm_socket_recv | code | docs/gx9-linux-command.md:92 | Linux/APU 侧（receive on ready socket）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验… |
| `0x3306c` | psm_general_dispatcher | code | docs/gx9-linux-command.md:93 | Linux/APU 侧（general event dispatcher）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文… |
| `0x335c0` | psm_elc_branch | code | docs/gx9-linux-command.md:94 | Linux/APU 侧（branch to ELC dispatcher）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文… |
| `0x11b8c` | camfcgi_msg_ctor | code | docs/gx9-linux-command.md:109 | Linux/APU 侧（event 0x6000 constructor）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文… |
| `0x5dea8` | psm_http_mode_table | data | docs/gx9-wifi-mode-decoder.md:3 | Linux/APU 侧（26-entry mode table）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 … |
| `0x2fdcc` | psm_cgi_getmode | code | docs/gx9-wifi-mode-decoder.md:4 | Linux/APU 侧（PsmCgi_GetMode）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA … |
| `0x2fc5c` | psm_query_extractor | code | docs/gx9-wifi-mode-decoder.md:5 | Linux/APU 侧（query value extractor）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；… |
| `0x34590` | bt_gatt_service_table | data | tools/gx9_bluetooth_protocol_verify.py:27 | Linux/APU 侧（8 GATT services）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 NOVA… |
| `0x13784` | bt_fact_read | code | docs/gx9-bluetooth-protocol.md:28 | Linux/APU 侧（BtSrvFact_ReadData）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 N… |
| `0x137f0` | bt_fact_write | code | docs/gx9-bluetooth-protocol.md:32 | Linux/APU 侧（BtSrvFact_WriteData）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 … |
| `0x34ed8` | bt_read_counter | data | docs/gx9-bluetooth-protocol.md:29 | Linux/APU 侧（factory read counter）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对… |
| `0x34edc` | bt_write_counter | data | docs/gx9-bluetooth-protocol.md:32 | Linux/APU 侧（factory write counter）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；… |
| `0x12f40` | bt_system_call_site | code | docs/gx9-bluetooth-protocol.md:44 | Linux/APU 侧（direct system() branch）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证… |
| `0xc0000000` | kernel_virtual_base | data | tools/gx9_kernel_symbols.py:20 | Linux/APU 侧（kallsyms virtual base）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；… |
| `0x80200000` | kernel_service_base | data | tools/gx9_kernel_symbols.py:21 | Linux/APU 侧（captured kernel start）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；… |
| `0x3e53a0` | kernel_export_range | data | tools/gx9_kernel_symbols.py:23 | Linux/APU 侧（export table start）；不在 03_program..09_postboot5 任一 ThreadX 明文内，无法用我们的明文验证；对 N… |

### 3.5 refuted（5）

| addr | name | src | ev |
|---|---|---|---|
| `0x03e8007c` | boot_literal_slot | docs/gx9-firmware-decryption.md:14 | program+0x7c 实际 = 0x4327cb4（文档称 0x04327cac，差 8）；该值指向 ARM thunk 0x04327cb4 |
| `0x04327cac` | boot_literal_value_claimed | docs/gx9-firmware-decryption.md:14 | program+0x4a7cac 处是 ARM 函数 FUN_04327ca8 内的 bl 指令，不是字面量 0x04327cac |
| `0x0412c6c0` | led_or_task_helper_1 | tools/gx9_sd_update_route_verify.py:74 | program+0x2ac6c0; 不在 Ghidra 函数表; ARM 首指令 sadd16eq pc, r7, r4；1.5 该处是字面量池(0x0617fc14)，代码从 0x0412c6c4 起 |
| `0x04622bac` | validation_ref_descriptor | docs/gx9-update-authentication.md:51 | program+0x7a2bac = (4245040937, 0x13e3bf79)，非 (64, 0x04622b6a)；1.5 真描述符在 0x04622c40 -> 0x04622baa |
| `0x04622b6a` | p256_public_point | docs/gx9-update-authentication.md:52 | 0x04622b6a 的 64 B sha256=ad50718d8962f0f7…≠文档 9f1c0f68…；同内容的 1.5 点在 0x04622baa |

---

## 4. 结构偏移与地址映射（这一节是我们"第一次把别人的偏移钉在自己明文上"）

| 项目 | 偏移 / 地址 | 实测 | 状态 |
|---|---|---|---|
| UPD 头魔数 | `file+0x200` | `panasonic\0` | verified |
| UPD 签名 | `file+0x220` | 64 B 非 `ff` 区 | 存在 |
| 内层 UPD 头 | `file+0x2A0` | `UPD\0\0\2\0\0\0\2\0\0MC28…` | verified |
| 目录记录数 | `file+0x2E8` | **36** | verified |
| 目录起始/步长 | `file+0x2EC` / 92 B | rec1=`loader1`，rec2 在 +92 处=`loader2` | verified |
| 签名覆盖区间 | `0x2A0 + 0x4C + 36×0x5C = 0xFDC` | 与文档算术一致 | verified（算术） |
| program 链接基址 | `0x03E80000` | 首指令 ARM `ldr pc,[pc,#0x74]` | verified |
| boot 字面量 | `program+0x7C` | 实际 **`0x04327CB4`**（文档写 `0x04327CAC`，差 8） | **refuted（文档值）** |
| boot 字面量目标 | `0x04327CB4` | ARM thunk `b 0x04327EC8`，Ghidra `thunk_FUN_04327ec8` | verified |
| scatter 记录表 | `program+0x100..0x160` | 6 条 `(src,dst,len,helper)`；helper=`0x03E800C8`(copy)/`0x03E800E4`(zero) | verified |
| 固定设置库影子（4 块） | `program+0x20000/0x40000/0x60000/0x80000` | 各 128 KiB，**逐字节等于** `11_eep_ow_a/12_eep_ow_b/13_eep_adj/14_eep_fix` | verified |
| 策略半字 | `program+0x9801A` = `eep_fix+0x1801A` = `0x03F1801A` | `00 00`（官方 1.5 为 0；低字节 0→1 即启用） | verified |
| 策略 1 KiB 块 | `0x03F18000` | 与 `eep_fix+0x18000` 的 1 KiB 完全相同 | verified |
| 条件块读选择子 | `0x03F1C404` | `0x0001`（0 时 0x3e 改走 `0x053FB844`） | verified |
| 固定库装载 | 文档 `0x0426AD4E` | 1.5 函数入口 **`0x0426AD3E`**（`push {r4,lr}`），文档址在其 +0x10 | partial（漂移） |
| flash 字节读 | 文档 `0x041FFECA` | 1.5 入口 **`0x041FFECE`**（`push.w`），文档址是前一函数尾 | partial（+4） |
| 扇区写包装 | 文档 `0x041FFD96` | 1.5 入口 **`0x041FFD9A`**（`push`），文档址是前一函数尾 | partial（+4） |
| 固定库 flash 坐标 | `0x40E00000` / 扇区 `0x7000` | `0x1A40000-0xC40000=0xE00000`，`/512=0x7000`；256 扇区 = 128 KiB | verified（算术） |
| AES key 偏移 | `program+0x8D0284`（服务 `0x84750284`） | 官方包里 16 B 全 0；key 只在 RAM 捕获；与运行时 `0x05ED1C28` 自洽 | partial（值不可验） |
| P-256 描述符（1.4 址） | `0x04622BAC` → `0x04622B6A` | 对不上：实际 `(4245040937, 0x13E3BF79)` | **refuted** |
| P-256 描述符（1.5 实测） | **`0x04622C40` → `0x04622BAA`** | `(64, 0x04622BAA)`；点 64 B 的 sha256 = `9f1c0f68…`（与文档一致） | verified |
| postboot3 LOAD 头 | `0x05370000` | `LOAD` + `0x089B0000`×4 + `0x0537001C`×2 | verified |
| postboot3 填充字 | `0x05370020` | `ff ff`（实测写的目标） | verified |
| ThreadX 版本串 | `0x0475022C` | `ThreadX SMP/Cortex-A7/RVDS Version G5.6.1.5.1 / v2.0rel2.6` | verified |

---

## 5. 分类说明

### 5.1 能直接当匹配种子的（59 个代码地址）

按段分布：**program 37 / postboot5 15 / postboot1 6**（另有 1 条服务别名 `0x84327C00`）。其中含金量最高的一组是 `gx9-lumimod-reference.md` 的 10 条（1.5 链接）：

| 功能 | 文档地址 | 我们明文 | Ghidra |
|---|---|---|---|
| 路径解析 | `0x040EBB49` | `0x040EBB48`（`push {r4-r6,lr}`） | `FUN_040ebb48`，80 B |
| open | `0x0409A0A5` | `0x0409A0A4`（`push.w`） | `FUN_0409a0a4`，402 B |
| read | `0x03FEF621` | `0x03FEF620`（`push.w`） | `FUN_03fef620`，220 B |
| close | `0x04098137` | `0x04098136`（`push.w`） | `FUN_04098136`，318 B |
| eglGetDisplay | `0x047F6D9D` | `postboot1+0x6D9C`，3 处 BL 入边 | 无表（postboot1） |
| eglChooseConfig | `0x047F73C7` | `postboot1+0x73C6`，5 处 BL | 无表 |
| eglSwapBuffers | `0x047F9CE7` | `postboot1+0x9CE6`，3 处 BL | 无表 |
| eglQueryFrameDMP | `0x047FA36F` | `postboot1+0xA36E`，2 处 BL | 无表 |
| vgDrawPathDataDMP | `0x048D5581` | `postboot1+0xE5580`，1 处 BL | 无表 |
| vgCreateImageStandardDataDMP | `0x048D568F` | `postboot1+0xE568E`，5 处 BL | 无表 |

**重要去重结论**：这 4 个文件 API **不是**我们 `out/equivalents.json` 里那组 `fs_open/fs_read/fs_write/fs_close`（我们的 `fs_open=0x04209A2C/112 B`、`fs_read=0x04209BEA`、`fs_close=0x04209BDC`、`fs_write=0x04209C28`）。两组地址不同、大小不同，是**两套东西**：我们那组是 ThreadX 的文件系统服务封装，LFR 这组是相机自己的 path/FAT 实现。LFR 这组是**新增资产，不重复**。

### 5.2 版本漂移组（19 条代码 = 11 漂移 + 8 函数内/指针；另 3 条数据值不可判）

1.4 的地址在 1.5 里的实际落点（全部由本仓库明文实测）：

| 文档（1.4） | 1.5 实际入口 | 说明 |
|---|---|---|
| `0x041B6128` model tag ctor | `0x041B612C` | +4；`0x041B6118..128` 是指针表（含 `0x0621933C`） |
| `0x041E7E3C` media/GPIO 谓词 | `0x041E7E40` | +4；文档址是 `cpsie i; bx lr` |
| `0x041FFECA` flash 字节读 | `0x041FFECE` | +4 |
| `0x041FFD96` 扇区写包装 | `0x041FFD9A` | +4 |
| `0x04179D02` | `0x04179D06` | +4；文档址是 `mov r0,r5; b` |
| `0x041FFFF0` | `0x041FFFF4` | +4 |
| `0x0412C6DA` | `0x0412C6DE` | +4 |
| `0x0421ACEC` queue send | `0x0421ACF2` | +6 |
| `0x0426AD4E` 固定库装载 | `0x0426AD3E` | **-0x10**；文档址在函数内 +0x10 |
| `0x041B5DE2` 解码键谓词 | `0x041B5DBC` | 真入口由 `0x03F79020` 的 `bl 0x041b5dbc` 证实；`0x041B5DE2` 是函数内第二返回块 |
| `0x042606AE` USB 回调注册 | `0x042606B0` | 文档址是前一函数 `bx lr` |
| `0x041F9164` 消息分配 | `0x041F9168` | 文档址是 `pop {r4,pc}` |
| `0x0412C6C0` | `0x0412C6C4` | 文档址是字面量池（`0x0617FC14`） |
| `0x040E5A38` 等 6 条 | 精确命中 | 无漂移 |

表中最后两行是对照：`0x0412C6C0` 已判 refuted（字面量池），`0x040E5A38` 是「精确命中」的反例。另外 8 条函数内/指针地址（`0x04319790` ThreadX 续点、`0x041AFAEC` 格式化内部、`0x041B60F4/0x041B579E/0x041B582C` 三个键转换器内部、`0x0402773E` 进度循环、`0x0425FFCC` 回调指针、`0x041B5DE2` 第二返回块）按设计就不是入口，价值是围出函数边界。

**规律：不能一律 +4。** 命中率最高的做法是：先按文档地址解码，若首指令是 `pop`/`bx lr`/`b`/字面量，则在 ±0x10 内找最近的 `push`/`push.w`/`sub sp` 作为真实入口，再用 `bl` 入边确认。

### 5.3 数据/结构：三个可直接落地的发现

1. **四个 EEPROM 影子区在 program 里是完整副本**：`program+0x20000/0x40000/0x60000/0x80000` 各 128 KiB，逐字节等于 `11_eep_ow_a`、`12_eep_ow_b`、`13_eep_adj`、`14_eep_fix` 四个独立组件。所以"设置区 = eep_fix 的镜像"这句话现在有明文证据，policy 的 `0x03F1801A` 与 `eep_fix+0x1801A` 是同一个半字。
2. **策略位是 0，且不是全局共享**：官方 1.5 的 `program+0x9801A` 为 `00 00`；`0x03F18000` 的 1 KiB 与 `eep_fix+0x18000` 完全一致。要持久化必须同时动 `eep_fix`（文档也这么说，我们现在能自己验证了）。
3. **公钥描述符 1.5 新址**：`0x04622C40` 存 `(64, 0x04622BAA)`，`0x04622BAA` 的 64 字节 sha256 = `9f1c0f68e2bad2b265fae5b36d625bf9bc0a9e6c49302542fa4a1815730829d1`，与文档 `POINT_SHA` 完全相同。**验签材料在 1.5 里的位置就此确定。**

另外：`0x03F1C404 = 1` 是"条件块读"选择子（置 0 后 `0x3e` 改走 `0x053FB844`），`0x03EA4000` 在官方镜像里是 `0000`（实测 `f2b0` 只在机主 RAM），AES key 槽 `program+0x8D0284` 在官方包里是 16 个 0（key 只在 RAM 捕获）—— 这两条是"值是运行时的，偏移是真的"。

### 5.4 字符串（5 条 verified + 2 条"根本不存在"）

| 字符串 | 地址 | 状态 |
|---|---|---|
| `a:\%s.upd` | `0x03F7C110` | verified（9 B，字面量） |
| `a:\%se.upd` | `0x03F7C11C` | verified（10 B，字面量） |
| `MC282` | `0x041B6170` | verified（由 `FUN_041b612c` 的 `ldr r1,[pc,#0x3c]` 引用） |
| `MC282` | `0x04077110` | verified（模型描述符表，后跟 `0x0443F0B4`/`0x0443F084`） |
| `ThreadX SMP/Cortex-A7/RVDS Version G5.6.1.5.1 / v2.0rel2.6` | `0x0475022C` | verified（58 B） |
| `a:\MC282.upd` 整体 | — | **不存在**：由 `a:\%s.upd` + 运行时 `MC282` 拼出（文档说"由代码生成"是对的） |
| `NET_EVT_LINUX_CMD` | — | **全部 ThreadX 镜像都没有**（属 Linux 侧 `psm`） |

### 5.5 Linux/APU 侧：明确不适用（含 26,938 个内核符号）

`gx9-linux-runtime.md:92-109` 与 `tools/gx9_kernel_symbols.py` 记录的是 **Linux 3.18.18 内核**的 kallsyms：从 RAM 捕获的 `0x80200000..0x80800000`（6 MiB）里离线展开出 **26,938 个核心内核符号**（4,585 个导出符号里 4,357 个名字/地址对上）。工具常量 `VIRTUAL_BASE=0xC0000000`、`SERVICE_BASE=0x80200000`（`gx9_kernel_symbols.py:20-21`）也说明这是"Linux 虚拟地址 + USB 服务地址"两套体系。

**对 NOVA（ThreadX 侧）不适用**，理由是硬的：

- 这些符号属于 **APU/Linux**，不是 ThreadX；NOVA 的 hook/指令替换全部落在 ThreadX 的 program/postboot 里。
- 我们在 `03_program / 05_postboot1 / 06_postboot2 / 09_postboot5 / 29_zimage / 30_rootfs1 / 31_rootfs2` 里搜 `_stext`、`kallsyms`、`linux_banner`、`Linux version 3.18.18` —— **一个都没有**（zImage 是压缩的，符号表在运行期内存里）。
- 同理，`psm`/`nwa`/`cam.fcgi`/`bt` 的 ELF 虚拟地址（`0x2AA68`、`0x111BC`、`0x11B8C`、`0x13784` …）是 **用户态 ELF VA**，文档自己也写"no established translation into USB service addresses"。**不要把它们当固件地址用。**

本表把这 41 条都收进了 `out/lfr_anchors.tsv`（kind=code/data，状态 partial，证据里写"Linux/APU 侧…对 NOVA 不适用"），目的只有一个：**留证，防止以后有人从文档里捡起来误用。**

### 5.6 被证伪的 5 条（都是"地址对不上"，不是"文档在骗人"）

| 地址 | 声称 | 实际 |
|---|---|---|
| `0x03E8007C` | 字面量 = `0x04327CAC` | `0x04327CB4`（差 8；目标仍是同一 ARM thunk 区） |
| `0x04327CAC` | 字面量所在/目标 | 该处是 `FUN_04327ca8` 内的 ARM `bl`，不是数据 |
| `0x0412C6C0` | LED/task 辅助入口 | 该处是字面量池（`0x0617FC14`），代码从 `0x0412C6C4` 起 |
| `0x04622BAC` | 验签描述符 `(64, 0x04622B6A)` | `(4245040937, 0x13E3BF79)`；1.5 真址 `0x04622C40` |
| `0x04622B6A` | P-256 公钥点 | 该处 64 B sha256=`ad50718d…`；1.5 真址 `0x04622BAA`（sha 对得上） |

---

## 6. 对我们下一步最有用的 10 条

| # | 锚点 | 状态 | 为什么有用 / 怎么用 |
|---|---|---|---|
| 1 | **native 文件 API 四件套** `0x040EBB49`(parse) / `0x0409A0A5`(open) / `0x03FEF621`(read) / `0x04098137`(close) | verified（Ghidra 入口） | 1.5 精确、带函数大小；和现有 SDK 的 `fs_*` 是两套，可直接支撑文档里那个 1,316 B 的 native plugin loader。**这是本次最干净的一组新种子。** |
| 2 | **updater 认证链** `0x04014F80` → `0x04027830 bl 0x0402CA74`(SHA-256) / `0x0402784A bl 0x0402AF82` → `0x0402AFD2 bl 0x0402B82A`(ECDSA)，检查点 `0x04027858` | verified（调用目标逐条核对） | 三条 `bl` 全部命中，说明 1.4→1.5 这段代码没动。要做"policy one 放行未签名容器"的分析，就从这条链和 `0x03F1801A` 下手，不用再猜。 |
| 3 | **策略半字** `0x03F1801A`（+1 KiB 块 `0x03F18000`，= `eep_fix+0x1801A`） | verified（值 0、块逐字节相同） | 我们第一次能在自己的明文里定位"policy 校验位"，而且知道它同时存在于 program 影子和 eep_fix，持久化必须两边都改。 |
| 4 | **固定库装载/回写** `0x0426AD3E`（文档 `0x0426AD4E`）+ `0x041FFECE`（读）+ `0x041FFD9A`（扇区写）+ flash `0x40E00000`/扇区 `0x7000` | verified（入口修正后）/算术 verified | 这是把 eep_fix 真正写进去的那条路；地址漂移已给出修正值，NOVA 若要做持久化必须用这三个入口。 |
| 5 | **USB 服务 dispatcher** `0x053FBD16` + handlers `0x34=0x053FBAF4`、`0x35=0x053FB9B6`、`0x38=0x053FBA3E`、`0x3a=0x053FA8D0`、`0x9b=0x053FB4E0`、`0x9c=0x053FB4AE`、`0x48=0x053FAA50`、`0x4a=0x053FA9E4` | verified（postboot5，全部入口合法） | 1.5 里全部对得上；`0x9b/0x9c` 是实测可读/可写的半字通道，`0x3a` 报 area（`0x22` 是固定库）。取 key、改 policy 的现成施工面。 |
| 6 | **SD 备用更新入口** `0x03F7BF94` + 格式串 `0x03F7C110/0x03F7C11C` + 模型标签 `0x041B612C` + `MC282@0x041B6170` | verified（入口 + 字符串逐字节） | 一条不用碰 flash 的更新研究路线；1.5 入口精确命中（选型函数 346 B），文件名字面量也确认了"由代码拼出、不是硬编码整串"。 |
| 7 | **1.5 P-256 描述符/公钥** `0x04622C40` → `0x04622BAA` | verified（sha 与文档一致） | 验签材料的确切位置。离线复算官方包签名、或判断"我们改过的目录能不能过"，都需要它。 |
| 8 | **postboot1 的 6 个 EGL/VG 入口** `0x047F6D9D/0x047F73C7/0x047F9CE7/0x047FA36F/0x048D5581/0x048D568F` | verified（prologue + BL 入边） | 1.5 图形 API 表，若以后做菜单/渲染实验可直接用；对 NOVA 主线不必须，但它是唯一现成的 1.5 图形符号表。 |
| 9 | **boot 链与 scatter 表** `0x03E80000`(ARM `ldr pc,[pc,#0x74]`) → `0x04327CB4` thunk；`program+0x100..0x160` 6 条 scatter；`0x05EB0000` 拷贝区 | verified | 解释"哪些数据在启动时被拷到哪"，也是 key 运行时地址 `0x05ED1C28` 的来源；做内存规划时直接复用。 |
| 10 | **ThreadX 版本串** `0x0475022C` + key 槽 `0x04750284` | verified / partial | 最快的"这段明文是不是 ThreadX 主镜像"判定 oracle；key 槽偏移可用于在 RAM dump 里定位 key（官方包里是 0，别找错）。 |

---

## 7. 复现与限制

```bash
# 1) 锚点表（本报告的全部数据）
cat out/lfr_anchors.tsv
# 2) 判据复核（任选一行）
python -c "import json;d=json.load(open('out/ghidra/gx9_b3e8/functions.json'));print([f for f in d['functions'] if f['addr']=='0x04014f80'])"
# 3) 策略/影子区复核
python - <<'EOF'
p=open('out/gx9_dec/03_program.bin','rb').read(); f=open('out/gx9_dec/14_eep_fix.bin','rb').read()
print(p[0x9801a:0x9801c].hex(), p[0x98000:0x98400]==f[0x18000:0x18400])
EOF
```

**做过的验证**：地址落在哪一段、capstone Thumb/ARM 双模式解码、Ghidra 函数入口/隶属、BL/BLX 目标集合（全段扫描）、字面量指针搜索、P-256 曲线上点校验、容器头/目录/签名区间算术、四块 EEPROM 影子逐字节、文件哈希对文档钉子。

**没做（也不该由这一步做）**：没有跑 Unicorn，没有复跑 LFR 的任何 verifier（它们要私有 RAM 捕获和 1.4 组件），没有连相机，没有改任何固件。因此：`verified` 是"**地址/值在我们的明文里成立**"，不等于"**其语义/运行时行为已被我们证实**"——语义仍以 LFR 文档为准，我们只证了"东西确实在那儿"。

**遗留风险**：

1. 19 条 1.4 链接/函数内地址的语义正确性依赖 LFR 文档；我们只把入口对齐了，没有做函数级语义复算。
2. postboot1/5 的入口判定没有 Ghidra 表背书，是解码 + 入口特征 + 入边 BL 三重证据；若后续有 Ghidra 工程，建议补表复核。
3. `0x04622C40` 是我们按 `(64, ptr)` + `POINT_SHA` 反推出来的 1.5 描述符位置，**还没**证明 updater 就是从它读的（下一步：在 `0x04027A9E` 的调用者里追这个指针）。
