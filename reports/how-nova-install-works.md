# NOVA 到底是怎么装上去的（给非逆向背景的读者）

> 一句话：**日常确实是"卡上放文件就能用"，但前提是这台相机被改过一次——那一次是真刷机。**
> 而且**这一次是可逆的**：安装器能刷回 Panasonic 原厂固件。

## 两层，别混

| | 什么时候 | 做什么 | 风险 |
|---|---|---|---|
| **第一层：装一次** | 只做一次，需要电脑 + USB | 安装器把相机"信任的签名公钥"在**内存里**换成 NOVA 项目的公钥，然后让**相机自己的升级程序**接受一份"Panasonic 原厂固件 + 3 处小改动"的包，刷进去 | **断电可能永久变砖**（没有公开修复手段）。相机会自己刷两次 |
| **第二层：日常使用** | 每次插卡开机 | 相机启动时若卡上有 `GX80LDR.BIN` 就跑它（那就是 NOVA），其余一切照旧。**NOVA 不往相机写任何东西** | 无。拔卡就是原厂相机 |

那"3 处小改动"是（`docs/installation-first-time.md`）：

1. 相机改成接受 NOVA 项目密钥签名的固件（原来只认 Panasonic 的）；
2. 开机时若卡上有 `GX80LDR.BIN` 就执行它；
3. 别的什么都不动。

## 它怎么绕过 Panasonic 签名的（很巧）

- Panasonic 的固件包是 ECDSA P-256 签名的，相机启动/升级时验签。
- NOVA 的安装器**不改 flash**，而是通过相机的 USB 维修接口（`04da:2370`）**只读地**读一块 RAM、把里面那 64 字节"信任的公钥"换成项目公钥（`installer/gx80inst/camera.py` 的 `ram_key_apply_builtin`）。
- 之后相机以为"Panasonic 签的"和"项目签的"是一回事，于是接受项目签名的包。
- 包本身是用**项目密钥**重签的：`installer/project/gx80_sign.py` + `installer/project/keys/gx80_custom_p256.json`（这个私钥是公开的，项目故意这么做）。
- 重启后 RAM 里的公钥恢复原样 → 相机又只认 Panasonic 的签名。所以"拔卡就恢复原厂行为""Remove NOVA 能刷回去"都成立。

## 对 GX9 意味着什么

这条链**全部是公开源码**（我之前说"没公开"，说错了，已更正）：

```
installer/gx80inst/     安装引擎（Python，纯标准库）：USB、读 RAM、打公开钥补丁、重建包、签名、选卡
installer/project/      签名工具 gx80_sign.py、项目密钥、SD loader（loader_v6_final.json）、测试 payload
installer/data/targets.json   每个机型的目标描述：版本字、RAM 公钥位置、hook 地址、loader 状态、包配方
installer/gx80inst/rebuild.py 解密→打补丁→重加密的完整实现，里面直接写着 GX80 的 AES key
```

所以移植到 GX9 = **写一个新的 `targets.json` 目标条目 + 一套 GX9 的钩子地址**，不需要重造安装链。具体要填的东西（都能在 GX80 条目里看到模板）：

| 字段 | GX80 的值（对照） | GX9 需要 |
|---|---|---|
| `version_word` + `version_word_addr` | `0x0120` @ `0xa0002` | GX9 的版本字地址（解密后能找） |
| `ram_key.key_addr` | `0x65b8d2`（RAM 里 64 字节公钥的位置） | GX9 的对应位置 |
| `packages[].recipe` | `pubkey @ program+0x63b8d2` | 同样的补丁点 |
| `loader_status` | `0x3f100`，payload `0x800000` | GX9 的（**`0x800000` 在 GX9 上不能用**：GX9 program 占 `0x80000..0x9F0000`，会压到固件；候选 `0x9F0000`） |
| hook 站点 | program `0x1A7EE0`（把 `bl` 改到 `0x3F000`） | GX9 的卡片启动钩子（要逆向找） |

这些**全部依赖 GX9 的明文**，也就是**那一把 16 字节 key**。

## 现在还差什么（精确清单）

1. **GX9 的 AES key**（16 字节，机型驻留）。← 唯一的硬阻塞，要一台 GX9（只读 20 分钟）。
2. GX9 明文解出来后：hook 站点、RAM 公钥位置、版本字、`loader_status`、payload 新装载地址（我已经算出候选 `0x9F0000..0xB33000`）。
3. NOVA payload 的 917 个地址映射（工具已就绪，精度 93.2 %，需要人工复核）。
4. 最后才是"刷一次"——这步有变砖风险，而且 **GX9 目前没有公开的变砖恢复方案**，要单独评估。

**源侧已经不用管了**：GX80 的 key 就写在 `installer/gx80inst/rebuild.py:19`（`83fb5ef0c369cfa8961284c73fc82090`），
我用它把 `GX80_V13.bin` 全解了：**21/21 节命中容器内的明文 SHA-256**。
