# 研究笔记（2026-12-13 ~ 12-14 通宵）

这些是"为什么这么设计"的原始记录，按时间顺序读也行，按主题查也好。

| 文件 | 内容 |
|---|---|
| `NIGHT-SHIFT.md` | 通宵的完整推进记录：达成什么、卡在哪、每个结论的证据、以及**两处自我撤回** |
| `ENTRY-OFFSET-TRAP.md` | 载荷入口偏移的坑：loader 永远跳 base+8，navv50 是靠两条 `movs r0,r0` fall-through 进去的 |
| `LUT-APPLY-CHAIN.md` | LUT apply 的完整调用链；上传门只有一个调用者且在 apply 内部 |
| `guard-misjudge.md` | 开机守卫（残留恢复）的逐站点分析；`stale=4` 到底是什么 |
| `RETRACT-guard-constants.md` | **一次自我撤回**：把 MUTE 常量当成 OSD 期望值导致的错误结论 |
| `egl-layer.md` | GX9 的 EGL/GL/VG 层：`eglSwapBuffers` 每帧根本不执行 |
| `gx9-api-table.txt` | 从 postboot1 挖出的 EGL/GL/VG 分发表（125 条，含地址） |
| `luminol-techniques.md` | Luminol（S5）的 LUT 与 UI 叠加做法，以及能移植到 GX9 的部分 |
| `teammate-patches.md` | 队友 FuchaZ 的 28 个补丁逐条读后的对比与可抄结论 |
| `keys-dead.md` | "所有按钮失效"的排查：我们到底写没写键 |
| `osd-plane.md` | GX9 是否有独立 OSD 平面（有，几何随画幅变） |
| `service-mode-ram.md` | service 模式读 RAM：可行性、地址映射、红线 |
| `service-mode-procedure.md` | 进 service 模式读内存的三步操作 |
| `strategy.md` | 当时的路线权衡（含已被证伪的几条） |
| `route-judgment.md` | 四条路线（A/B/C/D）的独立评估 |

## 诚实说明

里面有**被证伪后撤回的结论**（`RETRACT-*.md` 与 `NIGHT-SHIFT.md` 里标了"撤回"的地方）。
保留它们是有意的：**错误结论比没有结论更值得记下来。**

另外，所有真机结论都注明了"是否冷启动"——因为热启动（拔电池不清 RAM 之前）
会让上一趟的补丁留在内存里，污染判断。操作规范：**上机前拔电池 ≥2 分钟**。
