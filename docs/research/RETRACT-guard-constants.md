# 撤回：`guard_orig()` 常量与固件不符 —— 不成立

**时间**：2026-12-13 23:55（写完 FINDING-1.md 约 10 分钟后自查发现）

## 我错在哪

我把 `MUTE_SITE_ORIG = 0xB085B530` 的**第二半字**（`B530`）当成了 OSD applier 的期望值，
于是得出"`guard_orig(1) = B530B510` ≠ 固件 `B0CEB510`"的结论。

**实际定义**：

```
port/gx9/navv50/osd_off.c:21
#define OSD_APPLIER_ORIG 0xB0CEB510u   /* bytes 10 B5 CE B0 */
```

而 1.51 语料 `0x0407F9AA` 处实际就是 `B0CEB510` —— **完全一致。**

## 复算（7 个站点 vs 1.51 语料 `out/gx9_dec/03_program.bin`）

| 站点 | 地址 | 1.51 实际 | 常量 | 一致 |
|---|---|---|---|---|
| OSD_APPLIER | `0x0407F9AA` | `B0CEB510` | `B0CEB510` | ✓ |
| MUTE_SITE | `0x041B4EE4` | `B085B530` | `B085B530` | ✓ |
| MUTE2_SITE | `0x041B5C2C` | `FA90F7FF` | `FA90F7FF` | ✓ |
| LUT_SITE | `0x0403F31E` | `FB37F7FF` | `FB37F7FF` | ✓ |
| LUT_SITE2 | `0x0403F7B6` | `B8EBF7FF` | `B8EBF7FF` | ✓ |
| UI_RECV | `0x03F6D5B4` | `FC2FF2AD` | `FC2FF2AD` | ✓ |
| FUNNEL | `0x0480A442` | （在 postboot1，未比） | — | ? |

**⇒ "守卫常量与固件不符" 这个方向判错，FINDING-1.md 作废。**

## 换一个新假设（可能性更大）

```
日志 boot#4 → #5 → #6 一路递增，而用户每次只开一次机
⇒ entry() 可能在【一次上电里运行了多次】（卡挂载 / 重新挂载 / 多 mount 事件）
⇒ 第二次 entry 看到第一次自己写的补丁 ⇒ guard_class 判 "ours"
⇒ stale=4 ⇒ guard_put 把它们恢复成原厂字
   —— 而此时第一趟装的钩子/跳板可能仍然"活"着
⇒ 【边跑边被恢复】⇒ UI / 声音 / 模式出错
```

**这与"拔电池后仍 stale=4"完全相容**（因为那 4 个不是残留，是同一次上电里自己刚写的）。

**验证**：查明 `boot#N` 的自增依据；若基于卡上计数文件，则 `boot#` 递增 = entry 次数，
即可直接证明"一次上电多次 entry"。仿真里连调两次 entry 看第二次 `stale` 是否为 4。

**修法（若成立）**：
1. entry 加"本次上电只跑一次"的 RAM 闩锁（魔数 + 校验），或
2. 守卫判到 ours 时**不恢复、只记录**（那很可能是本次上电自己的补丁），或
3. 两者都做（推荐）
