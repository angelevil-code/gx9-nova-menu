# LUT apply 的完整调用链（2026-12-14 01:10，lead 复算）

## 结论

```
apply(sec)  0x0403E990     r0 = image + 0x14E4
    push {r4,lr}; sub sp,#0x20
    r4 = r0
    读 sec+0x00 (u32, 读了两次)、sec+0x04 (flags, 取 bit0/bit1/bit3)、sec+0x06 (u16)
    在栈上拼一个结构体
    bl 0x04040D00      → bl 0x040466C4
    bl 0x04040D0C      → bl 0x04046706
    bl 0x0403E87E      ← 【上传门】，全 program 只有这一个调用者（0x0403E9CE）
```

## 三条可直接用的事实

1. **上传门在 apply 内部**，所以"直接调用 apply"**不能**绕过签名比较。
   ⇒ 任何"零补丁"方案都必须自己把 `sec+0xB70` 的 8 字节签名改成与 shadow `0x06359738` 不同的值。
2. **`sec+0x00` 必须是合理值**（apply 读它两次放进结构体）。调用前应记录并在仿真里确认。
3. **`sec+0x04` 的 bit0/bit1/bit3 被读取**；我们卡上的表 flags 是 `0x07`（三位全 1）。

## 对 navv67 的意义

```
LUTMODE=3 的流程必须是：
   校验 → 写 729 节点 → 写新签名 → dcache clean(0xC20) → dsb sy → bl 0x0403E990(sec) → dsb sy
"只写节点不改签名然后调 apply" 一定被门挡掉（但保留当反证：预期 applied=0）。
```

## 复核方式

```
python - <<'PY'
# 全 program 扫 bl -> 0x0403E87E 的调用者
# 2026-12-14 实跑结果：1 个，0x0403E9CE（在 apply 内）
PY
```
