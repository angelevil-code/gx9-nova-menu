# GX9 密钥候选搜索（已排除的候选清单与证据）

> 目标：在不接触相机的前提下，用 `loader1`(4 KiB) / `dram_sleep`(6 KiB) 的明文 SHA-256 oracle，把**所有公开可得或可从文件内容猜出的候选 key** 过一遍，把"还能不能猜"这件事一次性钉死。
> 脚本：`fw/key_candidates.py` ｜ 结果：`reports/key-candidate-search.json` ｜ 复现：30 秒。

## 0. 结论

| 项 | 数值 |
|---|---|
| 去重后候选 key | **175** |
| oracle 试验次数（GX9，2 节） | **362** |
| 命中 | **0** |
| 与公开密钥指纹 `527bb069…31ac9b` 相同的候选 | **0** |
| 跨机型试打（GX80/GX8 × GM1/GM5/GH2 公开 key × 2 节） | 12 次，**全否** |

**这不是"也许还能再试试"**：候选 key 空间是 2^128，而公开渠道只公布了密钥的 **SHA-256 指纹**（不能反推）。下面所有 175 个候选都属于「公开来源」或「对文件内容做 KDF」两类；两类的上限就是本表。要继续只能换信息源（读相机 RAM），不是换字典。

## 1. 方法（可复现）

oracle = 目录里每节的 **明文 SHA-256**（已由 9 条 type=2 记录逐字节验证，见 `reports/upd-format.md` §5）。

```
对每个候选 key K:
  明文 P = AES128-CBC-decrypt(该节密文, K, rounds=5, IV=该节 slot)
  若 SHA-256(P) == 目录摘要 → 命中（同时再验 dram_sleep 一节）
另外单独检查 SHA-256(K) == 527bb069…31ac9b（公开到指纹这一层就能直接判定）
```

`loader1` 只有 4 KiB，单次尝试 ~0.1 s，所以整套 30 秒内跑完。

## 2. 候选来源（逐类计数）

| 类别 | 数量 | 来源 / 构造 |
|---|---:|---|
| KDF 猜测 | 116 | 对 `MC282` `GX9` `DC-GX9` `DC-GX7MK3` `GX9M2` `lumix` `panasonic` `0151` `1.51` `V15` `GX9__V15` 等字符串做 md5 / sha256[:16]，再加 `+MC282` `+GX9` `+panasonic` `+lumix` 盐 |
| 头部 16 B 窗口 | 42（去重后） | `file[0:0x2A0)` 内每 4 字节起点的 16 B 窗口（大量为全 0，去重后 42 个） |
| 头/签名派生 | 8 | `md5(file[0:0x40])`、`md5(file[0x2A0:0x2E0])`、`md5(file[0x200:0x220])`、`md5(sig[0x220:0x260])`、`md5(TOC[0x2EC:0x348])` 及各自 sha256[:16] |
| 常量 | 4 | 全 0、全 FF、`00..0f`、`0f..00` |
| 公开 key | 2 | GM1 `350481b566d22d5b89dc46775e644622`、GM5 `f630c6cfad87f78031327ba55193fa4c`（`nova-work/ocf/keys.json`，也被 GM5 仓库 README 引用） |
| slot 派生 | 2 | `loader1` 的 16 B slot 本身、slot XOR 0xFF |
| GH2 PTool key | 1 | `90b43b5ce34c6e667fb28376b5fa5c27`（S1M2 研究从 PTool 静态还原、用整段 MD5 验证过的旧机型 key） |

公开来源 URL：

* open-camera-firmware 密钥目录（GM1/GM5，`encMode3`）：https://github.com/iampaulc/open-camera-firmware （本地 `nova-work/ocf/keys.json`）
* GM5 仓库（公开 key 说明）：https://github.com/iampaulc/lumix-gm5-firmware-tools
* GM1 仓库：https://github.com/iampaulc/lumix-gm1-firmware-tools
* GH2 key 的还原与验证：https://github.com/Siegfried82/lumix-s1m2-research （`S1M2固件逆向_阶段结果汇总.md` §7）
* G9 同算法、同样不发布 key：https://github.com/flwrgirl/lumix-g9-firmware
* GX9 密钥位置/指纹：https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/gx9-firmware-decryption.md

## 3. 为什么"公开候选 + KDF"在结构上不可能成功

1. **密钥是运行期常驻值，不是文件内容的函数。**
   公开先例明确记录：GX9 的 key 是 ARM 主镜像里偏移 `0x8d0284` 的 **16 个原始字节**，从相机 RAM 读出后才拿到；仓库只发布它的 SHA-256 指纹 `527bb069f7940900d77f3878a71e9c8bc9a4ac39145a505a4b6fda83c331ac9b`。
   若 key 真能从文件/型号推出，作者没必要去读 RAM，也不会把它从发布物里删掉。
2. **同代其它机型也不共用 key。**
   我们实测：GM1/GM5 的公开 key 打不开 GX9（同样打不开 GX80/GX8，12 次全否）。GX8 研究同样只给方法不给 key。说明 key 至少是**按机型/固件**独立的。
3. **穷举不是选项。**
   128 bit 空间；即便每秒试 10^9 个也要 ~10^22 年。而我们的 oracle 在纯 Python 里约 10 个/秒——连"碰运气"都谈不上。
4. **第三方研究给出的负结果同向。**
   S1M2：33,090 个去重 key × 4 种 AES 方向 = 132,360 次试验，0 命中；
   S5M2X：17,496 种 KDF 组合，0 命中；
   两者都明确写了"这不是对密钥空间的穷举，但没有发现任何派生关系"。
   GX9 这边（本文）175 个候选 0 命中，是同一结论在更小候选集上的复现。

## 4. 唯一剩下的路径

不是字典问题，是信息源问题：**从一台真实的 GX9 上把 RAM 读出来，取 `program+0x8d0284` 的 16 字节**。
操作手册见 `reports/gx9-key-runbook.md`（20 分钟、只读、可验证）。拿到 key 后：

```bash
python fw/decrypt_upd.py --key <32 hex> --jobs 8 --out fw/decrypted
# 期望：27/27 encrypted sections verified
```

## 5. 复现

```bash
cd nova-gx9
export PYTHONIOENCODING=utf-8
python fw/key_candidates.py --other fw/gx80_GX80_V13.bin,fw/gx8/GX8__V22.bin \
  --json reports/key-candidate-search.json
# candidates=175 oracle_trials=362 / 0 hits / cross-model 12 次全否
```

判定逻辑在 `fw/key_candidates.py` 顶部写死：任一命中会打印 key 并写入 JSON 的 `oracle_hits`；指纹命中会进 `fingerprint_hits`。当前两者都为空数组——空数组就是"已排除"，不是"未测试"。
