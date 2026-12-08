# NOVA for DC-GX9 — port pipeline

> 这个目录是"拿到 GX9 的 16 字节 key 之后，把 NOVA 变成 GX9 版"的可执行管线。
> 现在没有 key（原因见 `../../reports/gx9-key-runbook.md`），所以管线全部 **fail-closed**：
> 缺证据就 exit 2，绝不产出"看起来能用"的二进制。

## 现在能做什么

```bash
cd nova-gx9
python port/gx9/pipeline.py --check     # 列出现在缺什么（exit 2 是正常的）
python port/gx9/pipeline.py --dry-run   # 用 GM1→GM5 两把公开 key 把整条机制跑一遍
bash   port/gx9/build-gx9.sh --check    # 构建预检
```

`--dry-run` 的输出应当长这样（实测）：

```
[dry] decrypt two official packages with their published keys
    gm1: armcode 0x340000 bytes decrypted + SHA-256 verified
    gm5: armcode 0x340000 bytes decrypted + SHA-256 verified
    pairs: 3136 (high 3039)
    gensdk exit=2 (non-zero expected: one symbol is deliberately unresolved)
```

## 拿到 key 之后

```bash
python port/gx9/pipeline.py --key $KEY --gx80-plain <GX80 明文目录> --out out/gx9_port
bash   port/gx9/build-gx9.sh --map out/gx9_port/gx9_addrmap.tsv --sdk out/gx9_port/sdk/gx9.h
```

管线分 6 段，每段都有独立验收：

| 段 | 做什么 | 失败会怎样 |
|---|---|---|
| 1 decrypt | 解 GX9 全部 `type=3` 节，逐节比对容器里的明文 SHA-256 | 任一节对不上就停（说明 key 错） |
| 2 pair | GX80 明文 ↔ GX9 明文，按段配对（program/postboot） | 缺文件列出缺哪个 |
| 3 map | 把上游 `addrmap_v12_v13.tsv` 的 917 个地址逐个映射，打 `high`/`medium`/`REFUSE` | 全是 REFUSE 时 exit 3 |
| 4 sdk | 生成 `sdk/gx9.h`；未解析符号写成 `#error` | 编译期就炸，不会带病上机 |
| 5 memplan | 校验选定的 payload 基址不与任何 GX9 段相交 | 相交就拒绝 |
| 6 build | 在 `build/gx9` 的 NOVA 副本里按 GX9 基址链接 | 需要 `tools/env.sh` 的 ARM 工具链 |

## 两道必须人工过的关

1. **`src/fwid.h` 的四字指纹**：GX9 只有 V1.5 一份镜像，没有第二版可以自证"这些 BL 站点不会动"。
   规则：从 GX9 **明文**里挑 4 个 BL 指令站点，要求
   (a) 站点本身不被 NOVA/SD loader patch；
   (b) 每个站点的 4 字节值在 GX9 V1.5 里唯一；
   (c) 把这 4 个值与 GX80 的同名站点对照，写进 `reports/gx9-fwid-evidence.md`。
   不要用 `0xdead…` 之类的占位常量。
2. **19 个 hook 站点的原字节契约**：每个站点在 GX9 上都要重新取原字节并在 `mksites9.py` 里断言；
   `theme2.c` 里那种"B.W 顶掉 4 字节 push.w 后用 `ldr.w pc, +5` 重放"的写法，**必须先确认 GX9 那条指令也是 4 字节**。

## 为什么不用上游的 `port13`

`port13` 是"同一份源码编译两次（v1.2/v1.3），地址只有分段平移"，它靠两镜像求锚点。
GX9 是另一台相机，没有第二份镜像 —— 只能靠函数指纹（`kit/mapgen.py`）+ 人工复核。
详见 `../../reports/nova-port-spec.md` §0 与 `../../reports/mapgen-validation.md`。
