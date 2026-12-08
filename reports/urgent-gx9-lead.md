# ⚠️ URGENT GX9 LEAD — 请先读这一页

- 时间：2026-12-05
- 触发条件：任务书要求"如果发现别人已经做出 GX9 的 mod 或公开了 GX9 的函数表，立刻单独写本文件"
- 触发依据：**GX9 命名函数地址表已被公开**（部分），且我们已在本地 V15 明文上逐条验证有效

---

## 1. 一句话结论

**没有人发布过可用的 GX9 mod。**
但 `flickering-star/lumix-firmware-research` 在 **2026-11-09** 公开了 **GX9 1.5 的命名原生函数地址 + 更新验签旁路点 + 第二条 SD 更新路径**，我们用 `out/gx9_dec/03_program.bin` 验证过这些地址在我们的副本上全部落在合法 Thumb 序言上。

这属于"别人已经公开了 GX9 函数表"——虽然是部分表，不是全量 261 个。

---

## 2. 三条硬情报

### 2.1 公开的 GX9 命名入口（已在本机 V15 上验证）

来源：https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/gx9-lumimod-reference.md
提交：`62781c52`（2026-11-09T09:23:30Z）等 3 个 GX9 相关 commit

| 名称 | GX9 地址 | 角色 |
|---|---|---|
| 路径解析 | `0x040ebb49` | 产出 drive 指针 / 相对路径 / index |
| open | `0x0409a0a5` | 只读打开，flags `0x0401` |
| read | `0x03fef621` | 状态与字节数分离，第二输出字为 count |
| close | `0x04098137` | flags 0 |
| `eglGetDisplay` | `0x047f6d9d` | 在 postboot1（不在 program） |
| `eglChooseConfig` | `0x047f73c7` | 同上 |
| `eglSwapBuffers` | `0x047f9ce7` | 同上 |
| `vgDrawPathDataDMP` | `0x048d5581` | 同上 |

本地复核（我跑的）：

```
0x040ebb49  b500 244a f202 4528   push {lr} ...        ok
0x0409a0a5  e9ff 4f81 b093 460c   push.w ...            ok
0x03fef621  e9ff 4f83 b09b 465f   push.w ...            ok
0x04098137  e9f3 4f81 b007 464f   push.w ...            ok
0x03f1801a  0000                  策略半字 = 0          ok
0x04014f80  2d e9 f3 4f           push.w {r0-r11,lr}     ok
0x0402b82a  70 b5 ba b0           push {r4-r6,lr}; sub sp,#0xe8  ok
```

> **判读**：1.4 的地址在 1.5 上没挪。可以直接当 Ghidra seed / 交叉验证锚点用。

### 2.2 更新验签旁路点（这是"能不能刷改过的固件"的关键）

来源：https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/gx9-update-authentication.md

- 签名覆盖：文件偏移 `0x2a0` 起 `0x4c + 36×0x5c = 3388` 字节（含组件名/偏移/大小/flags/明文哈希/CBC IV）
- 验签链：`0x040275da`（SHA-256 范围）→ `0x0402784a` → `0x0402af82` → `0x0402b82a`（椭圆曲线）
- 成功检查点：`0x04027858`
- **旁路候选**：验签路径会测 `0x03f1801a` 半字；官方镜像为 0，走签名校验；**在模拟器里改成 1 后，改过的目录不再调用 ECDSA**，直接进下一阶段（此时后续组件哈希校验栈标志也是 0）
- 真机已验证的只有 `0→1→0` 的 RAM roundtrip（policy 写回），**没有真的启动过 updater**
- lfr 自己的结论：*"This is a concrete candidate for permitting modified update contents. It has not yet been tested by starting the connected camera's updater or programming flash."*

> **判读**：这是我们目前看到的、唯一有真机写点验证的"改固件可安装"路线。风险：只测到 parser checkpoint，没测整链。

### 2.3 第二条更新路径（不依赖我们现有 hook）

来源：https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/gx9-sd-update-route.md

GX9 主程序会构造并查找：

- `a:\MC282.upd`（caller 参数 2）
- `a:\MC282e.upd`（caller 参数 3，优先）

关键地址：选择起点 `0x03f7bf94`、模型串构造 `0x041b6128`（tag `MC282`）、格式化 `0x041afaec`、updater 入口 `0x04014f80`、key 谓词要求位 `0x508`、三个 ADC key converter 在 `0x0621935a`。
停在"进入 updater 之前"，未证明能任意代码启动。

> **判读**：这是与我们 `GX9SD001` 完全不同的一个入口。如果它成立，GX9 可以走"官方 updater + 改过的 UPD"，而不需要卡上代码执行。优先验证它的成本比继续做 hook 低。

---

## 3. 没有 GX9 mod 的证据（截至 2026-12-05）

| 项目 | 状态 | 证据 |
|---|---|---|
| Magic Lumix（EOSHD） | S9 + GX80 已发布；**GX9 仅"on the to-do list"** | 帖子原文 "GX9 is on the to-do list." / "GM5 and GX9 to follow" — https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/ |
| LumiMod（Luminol / Lumix_Tool） | 仅 S5 / S5D | https://github.com/LumiMod/Lumix_Tool 明确"现阶段仅支持 DC-S5" |
| iampaulc 逐机型库 | 45 个 Lumix 机型，**无 GX9/GX80/G9/GH5/G85/G95** | 逐个 404 验证 |
| flwrgirl/lumix-g9-firmware | 只有 G9 | https://github.com/flwrgirl/lumix-g9-firmware |
| Rzbck/OpenGH5 | Planning，无产物 | https://github.com/Rzbck/OpenGH5 |
| GitHub 搜 `lumix gx9 in:name,description` | **0 结果** | API 2026-12-05 |
| 中文/日文/韩文论坛 | 只有工程模式按键、菜单解锁，无固件 mod | 见 prior-art.md §3 |

**唯一的 GX9 固件级公开成果，就是 lfr 那份研究（不含可安装镜像）。**

---

## 4. 时间压力

Magic Lumix 已把 GX9 明确写进排期，且其作者称"几周内"。他们走"USB 一次性激活 + 卡上执行"路线。
一旦他们发布 GX9，我们的差异化只剩"纯 SD 卡、不碰 USB、拔卡即原厂"。
**建议：先验证 §2.3 的 `a:\MC282.upd` 路径**（成本最低、与我们现有工作不冲突），同时用 §2.1 的地址把 Ghidra 分析跑起来。

---

## 5. 建议立即做的三件事（按顺序）

1. **拉 lfr 最新代码并比对本地副本**
   关键 commit：`c5a7b567`（08:33）、`62781c52`（09:23）、`7c43856b`（10:42），全部 2026-11-09。
   若我们本地 `nova-work/lfr` 早于这一天，等于漏了整份 GX9 二次分析。

2. **拿 §2.1 的 6 个地址当 seed，跑 G9 的 Ghidra 流水线**
   见 `reports/prior-art.md` §A1 的命令模板，`-loader-baseAddr 0x03e80000`，seed 脚本由 `G9SeedProgram.java` 改。

3. **离线复现 §2.2 的旁路**
   `tools/gx9_update_auth_verify.py --native` 可以在不接相机的情况下，验证"把 `0x03f1801a` 置 1 后改过的目录能过 parser"这条结论是否在我们自己的 V15 上成立。
   注意：**只做离线验证，不要先动真机 updater**。

---

## 6. 未证实 / 需要打问号的地方

- lfr 文档引用的 `docs/gx9-sd-boot.md`、`docs/gx9-plugin-resident.md`、`tools/gx9_lumimod_reference_map.py` **在仓库里不存在**（我按 tarball 全量核对过），说明该库只公开了子集，部分结论无法直接复现。
- lfr 自己标注 "All original project code was written by a chatbot"，且"未维护、不接受 PR"——引用时需自行复核。
- 126 个图形导出的映射方法（"GX9 own original name/function pairs"）工具未公开，需自己重写（`05_postboot1.bin` 里 `0x04bc42xx` 的 8 字节 `{code_ptr, name_ptr}` 表是入口）。
- Magic Lumix 开发者身份在论坛有 `kye` / `ac6000cw` 两种指向，G81 独立报告记为 "Andrew, EOSHD"，**未证实**。
