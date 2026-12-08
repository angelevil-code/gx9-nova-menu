> **更正（2026-12-06，实测）**：1.5.1 的 key 表在 `program` 文件偏移 **`0x8d02bc`**：
> `[u32 1][u32 0][16 B key][ASCII anchor "WZdHYAXg"]`，key 在 **`0x8d02c4`**、anchor 在 `0x8d02d4`。
> 早先文档写的 `0x8d0284` **在本版是 16 个 0**——当时能拿到 key 是因为解析器**按指纹搜整块**而不是按偏移。
> anchor `WZdHYAXg` 在整镜像里唯一，可作为**版本无关的 key 定位器**（先找 anchor，再往前 16 B 取 key）。

# GX9 固件密钥获取 Runbook（给手上有相机的人）

> 目标：从**你自己**的 DC-GX9（日版型号 DC-GX7MK3）读出 16 字节驻留 AES key，用它把 Panasonic 官方固件包解成明文。
> 时间：约 20–30 分钟。风险：只读操作，最坏是相机卡死、拔电池重启（本文操作**不写任何东西**）。

## 0. 为什么非要这一步

- Panasonic 的 `UPD` 包把每节用 **5-round AES-128-CBC** 加密，key 是**机型驻留**的，只存在于运行中相机的 RAM。官方包里没有 key，签名也不会泄露 key。
- 三个公开研究项目（`flickering-star/lumix-firmware-research`、`gavenomix/lumix-gx8-usb-service`、`iampaulc/open-camera-firmware`）**都刻意不发布 key 值**，只发布取法；OCF 甚至公开征集硬件 dump 来解锁这一类机型。
- 所以：**没有相机 = 没有 key = 没有 GX9 明文 = 没有地址映射 = 没有可用的 GX9 payload**。这不是工作量问题。

已公开且可核对的事实（来自 `flickering-star` 的 GX9 报告）：

| 项 | 值 |
|---|---|
| USB VID:PID（service 模式） | `04da:2370`（WinUSB；bulk OUT `0x01`，bulk IN `0x82`） |
| 读命令 | `0x5c` = 绝对地址 1 KiB 块读；`0x38` = 设置字读；`0x9b` = 绝对 2 字节读 |
| 主程序服务地址 | `0x83e80000`（长度 `0x970000` = 9,895,936 B） |
| **key 位置** | 主程序偏移 `0x8d0284` → 服务地址 **`0x84750284`** |
| key 指纹 | `sha256(key) = 527bb069f7940900d77f3878a71e9c8bc9a4ac39145a505a4b6fda83c331ac9b` |
| 主 RAM 镜像 sha256（用于对账） | `f6bbc883c4b845bbed2622aa386f09b0bc03f5ed20377851305bd0ccc56d5e07` |

## 1. 进 service 模式（厂商维修模式）

依据 Panasonic 维修手册 DSC1803005CE §6.1（p.33，二手托管副本见文末链接）：

1. 充满电的电池 + 插好 SD 卡，模式转盘打到 **P**。
2. **按住 `Playback` + `AF/AE LOCK` + `→`（右键）的同时开机** → 进入临时 service 状态。
3. 退出：直接关机（临时状态不落盘）。

> 进入后相机界面会变得不寻常（诊断态）。此时插 USB 到电脑，系统里出现 `04da:2370`。
> **不要**在 service 状态里按 MENU/SET 乱试（MENU/SET + AF/AE LOCK + ← 是诊断循环键）。

## 2. 准备主机

Windows（本文按 Windows 写；Linux 同理，用 libusb 后端）：

```bash
git clone --depth 1 https://github.com/flickering-star/lumix-firmware-research
cd lumix-firmware-research
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements-updater.txt      # pyusb + libusb
# WinUSB 绑定（若系统没自动装驱动）：用 Zadig 把 04da:2370 绑到 WinUSB
```

同一套工具也适用于 GX80/GX85（见 §5：源侧同样需要明文）。

## 3. 读 key

`flickering-star` 仓库的 `tools/lumix_service_read.py` 是只读读取器（拒绝写 opcode）。最省事的做法是**只读 16 字节**：

- 目标地址：`0x84750284`，长度 16。
- 用他们的 1 KiB 块读：读 `0x84750000`（1 KiB，必须 1024 对齐）。**1.5.1 实测 key 在块内 `+0x2c4`**
  （`0x847502c4`；`+0x284` 在本版是 16 个 0）。稳妥做法：在块内搜 anchor `WZdHYAXg`，往前 16 字节取 key。
- 想更稳：先读 `0x83e80000` 前 0x100 字节，确认开头是 `ldr pc, [pc, #0x74]`，再读 `0x84750200`。

把读到的 16 字节存成 `key.bin`（16 B），hex 形式记为 `KEY_HEX`。

读回来之后交给我们的解析器（它按发布过的指纹找人，不信偏移）：

```bash
python port/gx9/key_from_block.py gx9_block.bin
# 期望：KEY : <32 hex>   (offset 0x84, at expected offset)
#       sha256 : 527bb069…31ac9b  MATCH
```

**校验（重要，别跳过）**：

```bash
sha256sum key.bin
# 必须等于 527bb069f7940900d77f3878a71e9c8bc9a4ac39145a505a4b6fda83c331ac9b
```

对不上就说明读错地址/读错设备，回上一步，不要继续。

## 4. 用我们的工具验证 key（一条命令，绝对判据）

把 `key.bin` 的 hex 传给 kit，它会解密并**逐节比对官方包里存的明文 SHA-256**：

```bash
cd nova-gx9
python kit/gx9info.py decrypt fw/GX9__V15.bin --key $KEY_HEX --out out/gx9_dec
# 期望：36 节里 35 个非空节全部 MATCH，最后一行 35/35
```

只要有一节是 MATCH，key 就是对的（SHA-256 无法碰巧命中）；35/35 才是完整可用的明文。

## 5. 源侧：GX80 明文（已解决，不需要相机）

**不需要再折腾一台 GX80**：NOVA 自己的安装器里就写着 GX80 的内容密钥——
`repo/installer/gx80inst/rebuild.py:19`：

```python
KEY = bytes.fromhex("83fb5ef0c369cfa8961284c73fc82090")   # AES-5 content key
```

用它解 `fw/gx80/GX80_V13.bin`：**21/21 节全部命中容器里的明文 SHA-256**（`python tests/test_aes5.py` 里有这条断言）。
也就是说"源侧"是现成的，只剩下 GX9 那一把新 key。

（历史备注：如果以后要 GX80 V1.2 或别的机型，才需要按下面这段老办法取：

- 对一台 GX80/GX85 重复 §1–§3（GX8 的报告展示的是同一套 service 协议，key 位置按机型不同）；
- 或者向上游 `frxncyyy/nova` 作者要 `decrypted_v12/`（他明确说"bring your own"，但公开项目的惯例是可以问他）；
- 得到的目录结构按 NOVA 的习惯放：`decrypted_v12/program.plaintext.bin`、`postboot1/2/5.plaintext.bin`、`decrypted_v12loader/program.plaintext.bin`。）

> 现在直接用 GX80 的公开 key 解 V1.3 即可：`python kit/gx9info.py decrypt fw/gx80/GX80_V13.bin --key 83fb5ef0c369cfa8961284c73fc82090 --out out/gx80_dec`

## 6. 之后

```bash
python port/gx9/pipeline.py --key $KEY_HEX --gx80-plain <decrypted_v12 目录> --out out/gx9_port
# -> out/gx9_port/gx9_dec/*            GX9 明文
# -> out/gx9_port/gx9_addrmap.tsv      917 条地址的 GX9 映射 + 证据等级
# -> out/gx9_port/sdk/gx9.h            SDK 头（未验证的符号是 #error）
bash port/gx9/build-gx9.sh --map out/gx9_port/gx9_addrmap.tsv --sdk out/gx9_port/sdk/gx9.h
```

**验收门槛**（脚本里已写死）：映射表里 `high` 的比例必须 100%，出现任何 `medium`/`REFUSE` 构建脚本直接 exit 2。我们实测跨机型自动映射精度约 **93%**（见 `reports/mapgen-validation.md`），所以真实落地必须对 `REFUSE`/可疑项做第二道证据（反编译比对、仿真器单步、真机确认），不许"差不多就上"。

## 7. 安全与坑

- **只读**。不要碰写 opcode `0x9c`（`flickering-star` 只在一个固定的 RAM padding 字上验证过它）。
- service 模式有自动关机（约 4 分钟）。`gavenomix` 用"触摸屏保活"绕过；不然分块读会中断。
- 读错地址可能**当场卡死相机**：拔电池即可恢复，不会损坏固件。
- 读 1 KiB 块时**结束地址必须 = 起始地址 + 1024**，否则返回头成功但没有数据（这是 GX9 的已知行为）。
- 别在 service 模式刷任何东西：本文全程不写 flash，刷坏没有公开恢复路径。

## 8. 出处

- flickering-star/lumix-firmware-research：<https://github.com/flickering-star/lumix-firmware-research>
  - `docs/gx9-usb-service.md`、`docs/gx9-memory-reads.md`、`docs/gx9-firmware-decryption.md`、`docs/gx9-windows-service-connection.md`
- gavenomix/lumix-gx8-usb-service（GX8 复现，含保活技巧）：<https://github.com/gavenomix/lumix-gx8-usb-service>
- iampaulc/open-camera-firmware（容器与 encMode 说明、`keys.json`）：<https://github.com/iampaulc/open-camera-firmware>
- Panasonic 官方 GX9 固件页：<https://av.jpn.support.panasonic.com/support/global/cs/dsc/download/fts/dl/gx9.html>
- 维修手册托管副本（§6.1 service entry）：<https://www.scribd.com/document/609396269/panasonic-service-manual-gx9>
