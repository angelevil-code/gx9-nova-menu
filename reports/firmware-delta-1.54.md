# 我们刷的 1.54 到底改了什么（明文级证据）

> 2026-12-08 · 解密后逐字节比对 `fw/GX9__V15.bin`（官方 stock 1.51）与
> `out/gx9_pkg/step2b_real_loader.bin`（我们刷进相机的 1.54）。
> 方法：`kit.UpdImage.open()` → `by_name('program')` → `decrypt_section(key)` → 逐字节比。
> （不能直接比容器：AES-CBC 雪崩会让整段密文都不同 —— 直接比会看到 37,878 处差异，全是假象。）

## 结果：program 段明文 9,895,936 B，只差 **189 字节，共 4 处**

| # | 运行时地址 | 长度 | stock | 我们的 1.54 | 是什么 |
|---|---|---|---|---|---|
| 1 | `0x03E9F000..0x03E9F097` | 152 B | 全 `0xFF` | `7f b5 88 b0 21 4c 22 4e …` | **loader stub**（48 B 跳板 + 填充）|
| 2 | `0x03E9F100..0x03E9F11F` | 32 B | 全 `0xFF` | 全 `0x00` | **loader status** 清零 |
| 3 | `0x03F60002` | 1 B | `0x51` | `0x54` | **版本字**（1.51 → 1.54）|
| 4 | `0x0407D030..0x0407D033` | 4 B | `ff f7 5d fc`（`bl 0x0407C8EE`）| `21 f6 e6 ff`（`bl 0x03E9F000`）| **钩子**（改成了跳到我们槽位）|

`0x0407D030` 的新字节 `21 f6 e6 ff` 解出来 = `bl #0x3e9f000` ✓ 与槽位地址一致。

## 三键入口：**完全未改动**

| 地址 | stock 内容 | 我们 |
|---|---|---|
| `0x03F79020` | `3c f2 cc fe` | **未改** |
| `0x03F7905E` | `02 f0 99 ff`（Thumb `bl`）| **未改** |
| `0x03F7BF94` | `f0 b5 01 24`（`push`+`movs` 函数头，正是上面那条 `bl` 的目标）| **未改** |

**结论：我们的闪存里三键入口是官方原样的**（我们没有碰 `0x03F79xxx` 区域）。
所以"三键坏了"这件事在我们这台机器上**不应该发生** —— 如果实测按不出来，原因在别处
（组合键不对/区域不同/冷启动条件不满足），不在补丁。

## 给同项目另一路线的两条直接结论

1. **他们的 stage1 把 `0x83F7905E` 改成 `bl 0x84758000`(bx lr) 才毁掉三键**；我们这边只改
   `0x0407D030`(钩子) + `0x03E9F0xx`(stub/status) + 版本字，**三键原封不动**。
   → 想要"能加载卡上程序"又不想碰三键，用这个最小的改动集。
2. 他们说的 auto hook `0x83F79020`（运行时 `0x03F79020`）**我们没有使用**，那 4 个字节在
   stock 里是 `3c f2 cc fe`（不是 `bl`，更像一条数据处理指令），我们保持原样。

## 复现命令

```bash
cd nova-gx9
python - <<'PY'
import sys, hashlib
sys.path.insert(0,'.')
from kit import upd
key=bytes.fromhex(open('secrets/gx9_key.hex').read().strip())
def prog(p):
    img=upd.UpdImage.open(p); sec=img.by_name('program')
    d=img.decrypt_section(sec,key)
    return d[0] if isinstance(d,tuple) else d
a=prog('fw/GX9__V15.bin'); b=prog('out/gx9_pkg/step2b_real_loader.bin')
print('stock ', hashlib.sha256(a).hexdigest()[:16])
print('1.54  ', hashlib.sha256(b).hexdigest()[:16])
print('diffs ', sum(1 for x,y in zip(a,b) if x!=y))
PY
```

期望输出：stock `72f1c9063ed462c6`、1.54 `1d9a2d77c8154024`、差异 **189** 字节。

## 顺带验证的一件事

`program` 段 load 地址是 **`0x00080000`**（容器内），而我们一直用的运行时基址是 `0x03E80000` ——
两者差 `0x03E00000`。上面的"运行时地址"列已经做了这个换算，与 `out/gx9_dec/03_program.bin` 的用法一致。

---

## 12. policy 半字实测（2026-12-08）：**0x0000，不是跳过验签**

对方提出：`program+0x9801A`（运行时 `0x03F1801A`）的 u16 = policy：
`0 = 走 ECDSA`，`1 = 跳过`。如果我们是 1，就能解释"全 0 签名被接受"。

实测（解密后直接读）：

| 镜像 | 0x03F1801A | 含义 |
|---|---|---|
| 官方 stock 1.51 | `0x0000` | 走 ECDSA |
| 我们刷的 1.54 | `0x0000` | 走 ECDSA |

**所以"policy 跳过验签"这条被排除。** 我们的包确实是"全 0 签名 + policy=0"，而相机连续接受了三次
（1.52 / 1.53 / 1.54，见 `out/gx9_pkg/` 下三个包，签名区全部 64 B 为 0）。

### 他们读对了 ECDSA 分支（我复核过）

```
0402b86a: bl   0x402d7c6    ; 32 B 是否全零 -> 全零返回 1
0402b870: cbz  r0, 0x402b886
0402b876/0402b880 同理检查另两个 32 B
0402b884: cbnz r0, 0x402b8a2   ; 第三个全零 -> r0=1 -> 跳到 0x402b8a2
0402b8a2: movs r0, #0 ; add sp,#0xe8 ; pop {r4,r5,r6,pc}   ; 返回 0 = 失败
```

所以**核心确实拒绝全 0**。矛盾点因此在**上游**：谁在什么条件下调用它。
我们的线性反汇编在 9.9 MB 的 program 上会失步（自检：前 2 MB 解出 0 条 `bl`），**找调用者不可靠**，
已请对方提供调用链（update 路径 vs boot 自检）。

一个待验证的假设：**门可能在"签名是否非零"这一层** —— 非零才进 ECDSA，全零当作"未签名/开发包"放行。
这能同时解释"核心拒绝全零"和"我们的包能刷"。

---

## 13. 对方给的交换漏斗调用者细节（采纳）

```
0x047F4212  str  r0, [sp]        ; *out = 0（初值）
0x047F4218  bl   0x0480A442
0x047F421E  ldr  r0, [sp]        ; 读回 *out
0x047F4220  strh r0, [r1, #0xe]  ; 无条件覆盖 record+0x0E
```

三条都影响实现：
1. **必须写 `*out`（即我们钩子的 `*idxp`）**，直接写 `record+0x0E` 会被 `*out` 的初值 0 覆盖；
2. 该字段是 **u16**（`strh`），不是 u32；
3. 调用者**不检查漏斗返回值**，`return 1` 只影响漏斗内部。

我们的 `*idxp = r.idx` 正好写的就是 `&out` ✓ 与这三条一致。
