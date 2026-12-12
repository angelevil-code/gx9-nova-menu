# 别家 GX9 的 LUT 到底怎么“生效”：四家逐条对读（2026-12-12）

> **任务**：把另外四家做 GX9 的人“怎么让 LUT 生效”搞清楚，重点分“取景”和“拍出来的照片”两条路。
> **方法**：只读。① 克隆/读取四家仓库；② 读 novax9 issue #2–#6 全部正文与评论；③ **下载 novax9 v0.1.0–v0.1.3 的发布二进制并用 Capstone 反汇编对读**（这一步把 novax9 的闭源实现从“自述”提升到了 A 级字节证据）；④ 对照我们自己的 `port/gx9/navv26`、`navv28` 与 12-12 两份 LUT 报告。
> **纪律**：本文只新建这一份报告；没有改代码、台账、卡包、载荷，没有连相机。
> **证据分级**：**A** = 我自己在本机核过（字节/指令/二进制 diff/源码逐行）；**B** = 对方源码或对方真机日志（可复核的原始文件）；**C** = 只有自述/文档/截图，没有可复算证据。C 级一律不当事实用。

---

## 0. 先给结论（五句）

1. **四家最终收敛到同一条技术路线**：只补一个 **`0x0403F31E`**（`bl 0x0403E990`）调用点 → 在 `sec = image + 0x14E4` 里写 `flags=0x07 / value=0 / mode=7 / 729×4B 节点 / +0xB70 八字节签名` → 调原 `0x0403E990`。**没有一家在最终方案里做“按快门后再重新应用”**；`cmd3 0x0425392E` 一次快门钩子是 novax9 0.1.2 之前的假设，0.1.3 已放弃。
2. **“取景可见 + 照片带 look”两件事都有可核验真机证据的，只有 FuchaZ**（B 级：`FLIGHT2B2` 日志 + 三张 JPEG 的像素读数：`PANA4258` 蓝、`PANA4263` 暖橙、`PANA4272` 黑白）。他的做法是**单点 apply + `flags=0x07` + 每次无条件写 + 换表换签名 + 回放路径按 LR 还原**，没有第二个 section、没有快门钩子。
3. **Muyky 的配方与 FuchaZ 同构、而且更早公开**（单点 `0x0403F31E`、`0x07`、双缓冲、非缓存 OSD overlay）；但**他仓库里没有任何真机日志或 JPEG**，README 的 “Real-HW Verified” 是自述（C）。“照片带 look”只能算“高度可信、待证”。
4. **novax9 0.1.3 的机制我用二进制坐实了（A）**：补丁 `0x0403F31E`、写 `flags=0x07`（0.1.0–0.1.2 其实是 `0x05`）、`unit==1` 时写 `+0xB70` 单调串号签名、`dsb sy` 后再调 apply、调完把 `flags/mode` 还原、`0x05EC0B4C==0x3001` 回放跳过。但 **“照片带 look”仍只有作者自述（C）**：国行测试者用 0.1.2 与 **0.1.3-beta** 实测“照片仍不带”（B 级反例），0.1.3 正式版没有第三方复测。他的 `0.1.1` 为什么把 LUT 整个关掉，我也从指令里找到了原因（见 §2.4）。
5. **“界面占屏导致看不见 LUT”真正被解决的是 Muyky 和 novax9 的架构**：Muyky 把 UI 画进 OSD0/OSD1（`eglSwapBuffers` 内、非缓存、`dsb sy`），局部胶囊/卡片/胶卷架，**从不冻结视频面**；novax9 的菜单是 GPU overlay，**不拥有/不冻结相机的取景面**（连相机自己的 AF 框都会画到它菜单上面，这反而证明底层显示还在跑）。FuchaZ 是“冻结帧”菜单：菜单开着看不见，**退出后**取景有 LUT；我们和 Mujito 也是冻结帧全屏（我们 navv28 的 AWAY 就是为破这个做的，但未上机）。

---

## 1. 一张表看完

### 1.1 六个必答问题

| 问题 | novax9（v0.1.3） | Muyky（v5.2） | FuchaZ（navv 线） | Mujito（NAJMAH v1.0） | 我们（navv26/28） |
|---|---|---|---|---|---|
| **LUT 写到哪个结构** | `sec = image + 0x14E4`：`+4` 写 u32 `7`（flags=7、value=0）、`+8` 写 `7`、`+0xC` 起 0xB64 字节节点、`+0xB70` 8B 签名；**不写 `+0`（unit）** [A] | 同一 section：`sec[4]=0x07`、`u16@6=0`、`u32@8=7`、`+0xC` 729×4、`+0xB70` 签名；不写 `+0` [B 源码] | 同一 section；字段宽度实测 `+4` **u8**（`strb`）、`+6` u16（`strh`）、`+8` u32（`str`）；section 末尾 `0x14E4+0xC20=0x2104` [B 源码+日志] | 同一 section；`flags` 参数传 `0x07`、mode 7、729 节点、`serial + 'L' + 0x5800/0x4C33` 签名；不写 unit [B 源码] | 同一 section；`lut3d_apply_packed()` 写 `sec[4]=0x07`、value=0、mode=7、节点、签名；不写 unit [A 源码] |
| **怎么触发 apply** | 补丁调用点 `0x0403F31E` → `0x0475DA14`；保存原 `flags/mode` → 写表/签名 → `dsb sy` → 调 `0x0403E990` → **还原原 `flags/mode`**；`0x05EC0B4C==0x3001` 时跳过写入直接调 apply [A] | 单点 `0x0403F31E` trampoline：`push{r4,lr}`→`gx9_lut_before(sec)`→`mov r0,r4`→`blx 0x0403E991`；**只挂一个调用点**，不挂 `0x0403F7B6` [B 源码] | 两种实现：① 自己线 = 钩函数入口 `0x0403E990`，按 **LR** 分流（`0x0403F322` 取景/拍照 → 写；`0x0403E07A` 固定图像/回放 → 清回原厂）；② navv20 = 两个调用点 `0x0403F31E`+`0x0403F7B6` 装同一 8B 跳板，relay 按 LR 分流 [B 源码] | 补丁 `0x0403F31E` → 跳板 `0x03E9F0CC` → `gx9_lut_inject_cb` → `gx9_hal_apply_lut3d()`；未处理回放 [B 源码] | 两个调用点 `0x0403F31E`（`bl`）与 `0x0403F7B6`（`b.w`）都装到同一 8B 跳板，relay 按 LR 分流；dispatcher 写，固定图像清回原厂；内联 DCCMVAC + `dsb sy` [A 源码] |
| **取景能看到吗** | 能（相机的显示链自己施加 LUT，菜单只是 overlay，不冻结取景面）；**菜单全屏时被菜单遮住**，关掉菜单即可见。AF 框会画到菜单上面，说明底层显示未停 [B/C] | 能（声称）。UI 是局部 OSD 叠加（Pill/560×124 HUD/680×380 胶卷架），视频面归相机，取景一直实时 [B 代码 / C 现象] | **能**（真机）：F2B2“预览出 LUT”；12-11 回放门控后“取景有 LUT、回放恢复原色”，`apcalls=1645 apbl=1553 apbw=92 apfix=92` [B] | **未上机**。按代码是全屏冻结帧（前面板 band presenter），与我们的“抢屏”同型，大概率菜单期间看不见；未证 [B 代码 / 未证] | **未证**。navv26 一类载荷按住屏幕期间是“冻结帧 + 菜单”，LCD 根本不是实时取景；`navv28` 的 AWAY 模式已实现“放行真实 swap、不抢屏”，但只过了离线等价/断言，**未上机** [A 源码 / 未证] |
| **拍出来带吗** | 0.1.3 自述“真机验证，JPEG 带 look、换 film 跟随”（C）。机制 A 级成立（`unit==1` 写签名、0.1.3 才写签名）；但 **0.1.3-beta 在国行机上实测仍不带**（B 反例），正式版无第三方确认 | 自述“Live View + JPEG 双生效、Real-HW Verified”（C）。仓库 65 个文件里 **0 个日志/JPEG**，无证据 | **带**（B）：`PANA4258.JPG` 电脑直读蓝 `(36,114,186)`、`PANA4263` 暖橙 `(204,124,9)`、`PANA4272` 高对比黑白（R=G=B）；对应日志 `apwrite=489/apwflags=7`。注意：原始 JPEG 不在仓库，像素值是作者记录；且最新 navv 线（LUT 强度）**未再在电脑上核对** | 自称有，但 README 明说 “has not been tested on a real camera”（C/未证） | **未证**。12-12 已做好“纯亮度反相 LUT”判决卡（`NOVALUT.BIN` 2948 B，`sha256=6cbcb8ad…9408`），但本轮没有真机，没拍 |
| **有没有“不占屏”的用法** | 有：菜单/胶囊是独立 display-layer overlay，不冻结视频面；但菜单本身仍是全屏 [B/C] | **有**：`0x047F9E0C`（`eglSwapBuffers` 内）把预渲染 HUD 写非缓存 `OSD0/OSD1`（`0x19A2C800/0x19DB0800`）+ `dsb sy`；局部胶囊/卡片/胶卷架，不抢视频面 [B 源码 / C 现象] | **没有**：冻结帧菜单设计，菜单期间看不到实时 LUT；退出后取景有 LUT | **没有**：全屏冻结帧（front buffer band presenter），与我们的 novahold 同型 [B 源码] | **有设计、未上机**：`navv28` AWAY=1 时 swap hook 返回 0、不抑制/不改 index/不合成，相机自己的帧直接上屏；Fn2 点按切菜单/直通，长按退出 [A 源码/B 离线测试] |
| **真机验证到哪一步** | 作者 EU 机 + 国行机测试；0.1.0 取景 OK → 0.1.1 全关 → 0.1.2 取景恢复、JPEG 不带 → 0.1.3 自述照片修好；**无第三方对 0.1.3 正式版的复测**（C） | 自述全项真机验证（C），无日志/截图/JPEG；被 novax9 与 FuchaZ 独立引用 | **最完整**：Flight 2A/2B/2B2/2B3/2B3b（12-09）、v4 菜单+LUT 闭环（12-09）、N12（12-10）、LUT 回放门控（12-11，`apfix=92`）；当前最新 `f6efe704`（LUT 强度）**未上机** [B] | 0：作者明确“only Unicorn 仿真、未上真机”；14/14 dirty-RAM 测试也是自述（C） | LUT 链路 **0 次真机**；菜单/设置等 10 项上机过。navv28 AWAY 未上机 [A 记录] |

### 1.2 实现细节对比（决定成败的那几行）

| 细节 | novax9 0.1.3 | Muyky | FuchaZ | Mujito | 我们 |
|---|---|---|---|---|---|
| `flags` | **`0x07`**（A：`movs r0,#7; str r0,[sec,#4]`；0.1.0–0.1.2 是 `0x05`） | `0x07`（B 源码） | 默认 `0x07`；旧路径硬编码 `0x05`；纯亮度 A/B 尚未做 | `0x07`（B 源码） | 默认 `0x07`；`0x05` 可配 |
| `+0xB70` 签名 | **只有 0.1.3 写**；`unit==1` 时才写；串号来自 `0x0478C178`（在 `0x0475D760` 的表指纹段里自增；是否每次换表都走到这段，未逐步跟踪）[A] | 写；单调 serial，`'L'`/`0x4C33` [B 源码] | 写；`sig_write()` 与 spec 逐字节一致；比较器 `0x0423C628` 忽略 byte3 [B] | 写；同格式 [B 源码] | 写；每张表一个 serial；强度档也改 serial |
| 写后屏障 | **`dsb sy` 再调 apply** [A] | `dmb sy` 翻双缓冲（代码注释）；调用路径未见 `dsb` | 先只有固件 `dcache_clean`（结尾 **`dmb sy`**）→ 断电重启花屏；补 **`dsb sy`** 后花屏消失 [B] | 使用 `dcache_clean`/`icache_inval_smp`，未见 `dsb` 在 LUT 写入后 [B 源码] | 内联 DCCMVAC + `dsb sy`（两条路径都清 `0xC20`）[A] |
| 写后是否还原 `flags/mode` | **还原**（保存 `r8/sb`，apply 后写回）[A] | 不还原（关闭时才清） | 不回放路径才清；dispatcher 路径不还原 | 不还原 | dispatcher 路径不还原；固定图像清 0 |
| 回放/二次分级 | 用 `0x05EC0B4C==0x3001` 跳过写入 [A] | 不处理；因为只挂 `0x0403F31E`，回放走 `0x0403F7B6`，天然不经过他 [B 推论] | 按 LR 分流：`0x0403E07A` 清 `flags/value/mode=0`，**不写 `sec+0`** [B] | 不处理 | 按 LR 分流，同 FuchaZ |
| 钩子粒度 | 调用点（4B `bl`） | 调用点（4B `bl`） | 函数入口 `0x0403E990`（覆盖两个 caller）或双调用点 | 调用点（4B `bl`） | 双调用点 + LR 分流 |
| 装钩安全 | 校验 `"DC-GX9"` + 版本**恰为** `0x0151` + `0x0403F31E` 原字 `0xFB37F7FF`；**任一项不符只跳过 LUT 补丁（把版本字记到 `0x047B44C0`），不整体拒绝**；SMP cache 同步 [A] | 校验原字；`DCCMVAC+ICIALLUIS+BPIALLIS+DSB+ISB` [B 源码] | IDGATE 版本白名单 `0x0151..0x0154`（他们自己机身是 `0x0153`）；站点回读 [B] | 校验原字 + 双 loader base | IDGATE + 站点收养/回读 |
| 节点来源 | 每 film 2187 B 原表按 0x88B 索引，钩子里拷到 `+0xC` | 双缓冲 `g_lut_buf[2]`，翻 active index | `nav_lut_set()` 重打包，换 serial | 卡上 `NOVALUTS.BIN` 扫描，`lut9` 组合 | 卡表/强度混合，`lut9` 逐字节对齐上游 |

> 一个反直觉但重要的事实：**novax9 0.1.3 在调完 apply 后把 `flags/mode` 还原了**。这只有在“LUT 是在 `0x0403E990` 调用期间被烘进硬件/图像、编码器之后不再读 section”的模型下才成立。这与他文档里“single funnel bakes into JPEG”自洽，但与我们 12-12 报告里的 H1（拍照链稍后重建 section、覆盖我们的写）**表面上冲突**。这条冲突目前没有真机裁决，见 §8。

---

## 2. novax9：闭源发布，但四个 BIN 把答案写在里面

### 2.1 公开文档怎么说

- `docs/CAPTURE-LUT-SPEC.md`（[链接](https://github.com/hoangphi01/novax9/blob/main/docs/CAPTURE-LUT-SPEC.md)）：
  - §1（第 13–16 行）：“只有一个硬件 3D-LUT MMIO 漏斗，取景与 JPEG 共用；在 push 处调色就同时调两者，没有独立编码通路。”
  - §2（第 26–38 行）：两个 caller —— `0x0403F31E`（`bl`，取景+拍照 dispatcher）、`0x0403F7B6`（`b.w`，回放/自动回看）；**要调色就拦 `0x0403F31E`，回放不要动**；怕二次分级就按 `*(u16*)0x05EC0B4C`（`0x1001` 取景 / `0x3001` 回放）门控。
  - §3（第 41–63 行）：`sec=image+0x14E4`，`unit` 不要动；`flags` 的 bit1 = luma；`0x05` 丢 Y、`0x07` 全通道；`mode=7`；`+0xB70` 8B 签名。
  - §5（第 71–91 行）：比较器 `0x0423C628` 比 bytes 0/1/2 与 `u16@4/u16@6`，**忽略 byte3**；缓存 `0x06359738[unit]`；常量签名 = 照片冻结在第一卷。
  - §6（第 93–103 行）：HOT 禁止 `0x04230A02`（~1236/s）、`0x041C7E80`（拍照 builder）；`0x0403F31E` 安全（低频 dispatcher 调用点）。
- `docs/DEVELOPER.md`：前半段（“Where to start”）仍是旧叙事“拍照链从不经过 colour engine，要把取景的调色镜像到 capture/encode”，并给 `cmd3 0x0425392E` 一次快门钩子的建议；后半段（“FIXED in 0.1.3”，第 90 行起）改口为“单漏斗 + 每 film 签名 + 全通道 flag”。**同一份文档里两种叙事并存**，前者是历史保留，后者才是 0.1.3 的结论。读的时候不要拿前半段当现状。
- release/changelog（[v0.1.3](https://github.com/hoangphi01/novax9/releases/tag/v0.1.3)）：0.1.3 修了“saved photos 不带 look / 停在第一 film”，并声称：
  - 一个硬件漏斗同时调取景和 still；
  - 每 film 变化签名让换 film 重新上传；
  - **completion barrier**（切换后第一张不花）；
  - **lock-free double buffer**（快速切换不撕裂）；
  - SMP-safe cache、playback guard、装前身份闸门。

### 2.2 我把 v0.1.0–v0.1.3 的发布 BIN 下下来对读（A）

四份 `GX9LDR.BIN` 都能从 release 资产直接下载（无需 key）：

| 版本 | 资产 URL | 大小 | sha256 |
|---|---|---:|---|
| v0.1.0 | `https://github.com/hoangphi01/novax9/releases/download/v0.1.0/GX9LDR.BIN` | 206,688 | `d72fbdb1e3c503ff39f42454c093a5917367fd36d06b69988962044d831a87af` |
| v0.1.1 | `.../v0.1.1/GX9LDR.BIN` | 206,760 | `4d98f32666f371f32fb5e867c95fe1621b604cdef3a1dfdb52dd5bd8f3ccd9c9` |
| v0.1.2 | `.../v0.1.2/GX9LDR.BIN` | 206,752 | `b3f623ba96e53707526c1d3d19d7d5f91c0b6adc196c6a25d0d6a2b6a29f9e28` |
| v0.1.3 | `.../v0.1.3/GX9LDR.BIN` | 213,392 | `03b552175918fd5325b510c80fca2e9445bc0732b3bcf27c31093989f1ea07d2` |

反汇编口径：`GXLD` 头后代码，基址 `0x04758000`（novax9 loader 把 `GX9LDR.BIN` 读到这里；FuchaZ 的 loader 分析见 [PROGRESS §13](https://github.com/FuchaZ/gx9-firmware-lab/blob/main/PROGRESS.md)）。Thumb-2，Capstone 5.0.7。所有地址都能用这两个前提复现。

关键地址（v0.1.3）：

| 地址 | 指令/含义 |
|---|---|
| `0x0475D4D6` | 校验 `*(u32*)0x0403F31E == 0xFB37F7FF`（前面 `0x0475D1CE/0x0475D1D4` 分两半读入）；不符跳到 `0x0475D590`（只记版本、跳过 LUT 补丁） |
| `0x0475D4E8` | `movw/movt #0x0475DA15` + `bic #1` → 跳板目标 **`0x0475DA14`** |
| `0x0475DA14` | hook 入口：`push {r4,r5,r6,r7,r8,sb,lr}` |
| `0x0475DA84` | `r8 = sec[4]`、`sb = sec[8]`（保存原 flags/mode） |
| `0x0475DA84–0x0475DAC8` | 选表：`0x047AEF30 + idx*0x88B` / 用 `0x047B22E0` 的 active 索引；`0x88B=2187` 是每 film 的 6-bit 表 |
| `0x0475DACE–0x0475DADC` | `dcache_clean(sec+0xC, 0xB64)`（`0x0432688C`） |
| `0x0475DADE–0x0475DAE4` | `movs r0,#7; str r0,[sec,#4]; str r0,[sec,#8]` → **flags 0x07（u32 写，顺带 value=0）、mode 7** |
| `0x0475DAE6–0x0475DAEA` | `ldr r0,[sec]`（unit）；`cmp r0,#1`；不等于 1 就跳到 `0x0475DB46`（**只有 unit==1 写签名**） |
| `0x0475DAFA–0x0475DB42` | `r0 = *(u32*)0x0478C178`；写 `+0xB70` bytes0..2=serial、byte3='L'、`u16@4 = 0x5800 OR (serial>>24)`、`u16@6=0x4C33`；`dcache_clean(sec+0xB70,8)` |
| `0x0475DB46–0x0475DB4C` | `mov r0,r4; dsb sy; blx r6`（r6=`0x0403E991`）→ **DSB 后调真 apply** |
| `0x0475DB4E–0x0475DB52` | `str r8,[sec,#4]; str sb,[sec,#8]` → **还原原 flags/mode** |
| `0x0475DA5C–0x0475DA7A` | 读 `0x047AE3B0` 状态；`0x05EC0B4C` 读 u16 与 `0x3001` 比较，相等就跳过写入直接 `bx ip`（apply）→ **回放门控** |
| `0x0475D790–0x0475D79C` | 表重建函数里对表做 256B/base-131 指纹后 **`++*(u32*)0x0478C178`** → 换表时串号变 |

**这四段放在一起，novax9 0.1.3 的实际机制就是**：

```
0x0403F31E: bl 0x0403E990   ← 被改成 bl 0x0475DA14
  0x0475DA14:
    save sec[4], sec[8]
    if UI mode == 0x3001: bx 0x0403E990      # playback: 不写
    copy 2916 B nodes -> sec+0xC; dcache_clean(sec+0xC, 0xB64)
    sec[4..7] = 7 (u32), sec[8..11] = 7
    if sec[0] == 1:                          # stills
        serial = *(u32*)0x0478C178
        write 8B signature at sec+0xB70; dcache_clean(sec+0xB70, 8)
    dsb sy
    call 0x0403E990(sec)
    restore sec[4], sec[8]
```

**没有第二个 apply 钩子，没有第二个 section，没有按快门重放。** 也对上了 spec §5 的签名格式（我们逐字节核过：这就是他们文档写的布局）。

### 2.3 “一个 section 还是两个？”

- **一个 section 布局**：`image+0x14E4`，长度 `0xC20`（FuchaZ 的 `0x2104` 证据也独立对上了）。`+0x205C` 不是第二个 section，它是 `0x14E4+0xB70+8 = 0x205C`，正好是签名后 8 字节——我们 12-09 的审计已经裁决过 “`+0x205C` 是错的说法”。
- **两个 image/unit 实例**：同一 section 偏移，`sec[0]` 由固件填 0/1；novax9 不覆盖它，只对 `unit==1` 手写签名。**但“unit 1 = stills”并没有被硬件闭合**（见 §4.4 与 §8）。

### 2.4 版本演进：0.1.1 为什么把 look 关了、0.1.2 为什么照片冻结（指令 A + 现象 B）

这是文档只写“a wrong assumption”而没写清的部分，我从二进制里读出来了：

| 版本 | hook 里的关键指令 | 后果 |
|---|---|---|
| **0.1.0** | `movs r0,#5; str r0,[sec,#4]`、`movs r0,#7; str r0,[sec,#8]`、拷节点、**无签名**、无 `dsb`、调 apply 后还原 | 取景“看起来有”（0x05 丢 Y，色度仍在）；照片无签名 → 不重传/冻结 |
| **0.1.1** | 新增门：`ldr r2,[sec,#8]; cmp r2,#7; bne skip` —— **只有 section 当前 mode 已经是 7 才写** | 固件在两次 apply 之间把 mode 重置为 0（FuchaZ 日志 `apmode=0`），于是几乎每次都被 `bne skip` 跳过 → **LUT 整个没了**。这就是“0.1.1 禁用 look”的真实根因，比“假设错了”精确得多 |
| **0.1.2** | 去掉 mode==7 门；`flags=5`；仍无签名 | 取景恢复；照片停在本次会话第一卷（签名不变 → committer 跳过上传）；Y 通道仍丢 |
| **0.1.3** | `flags=0x07`；`unit==1` 时写 8B 签名；`dsb sy`；apply 后还原 `flags/mode`；回放 `0x3001` 跳过；模型/版本 `0x0151`/原字 `0xFB37F7FF` 三项都过才装 LUT（不符只跳过，不拒绝） | 他们声称的“照片带 look + 跟随切换 + 第一张不花”就对应这四件事：**0x07、签名、DSB、还原** |

> **可抄的教训**：不要用“section 当前 mode/flags 是否已经是 7”做写入门——固件每帧会把它们重置。写就无条件写。我们 `lut3d_apply_packed()` 目前就是无条件写，保持。

### 2.5 issue #2–#6 里真正有用的信息

- **#2（国行机，OPEN）**：0.1.1 取景/JPEG 都不变 → 0.1.2 取景恢复、JPEG 仍不带 → **0.1.3-beta 仍不带**（JimiZhou，12-11 02:44，逐像素在电脑上核过）。维护者 21:59 说 0.1.3 修好并请复测，**之后没有国行复测记录**。另有 macOS exFAT 卡误报“卡满”，相机内格式化后正常（运维坑）。
- **#3**：0.1.1.3beta “取景正常、换 look 取景会变，但 JPG 停在第一个 look”；还报 AF 半按闪。维护者确认是 captured-path bug，指向 #4。
- **#4（核心）**：维护者先给 `cmd3 0x0425392E` 一次快门钩子的假设；Muyky 12-11 12:33 回帖给出真机验证的单漏斗方案（与本文 §2.2 一致：不要 PS 0x0c、不要 slot 表、不要 0x074F2544、不要包 `0x041C7E80`；`sec[4]=0x07`、`sec+0` 不写、729 节点、8B 签名、`0x0423C628` 忽略 byte3、SMP cache 序列、回放 `0x05EC0B4C`）；FuchaZ 随后用 LR 分流和 DMB-vs-DSB 补全；维护者 21:43 宣布 0.1.3 修好。**“按快门后重新应用”在这里被放弃**。
- **#5（AF 半按）**：不是 LUT 问题。6 支镜头实测只有 Olympus 12-40 f/2.8 复现（MF 不复现）→ AF 触发的取景几何/分辨率变化；novax9 的 overlay **把几何只抓一次**，于是用旧几何画 → 拉伸。修复方向 = 几何变化时重新 latch（未发版）。
- **#6（FuchaZ 开的）**：给出反例——他的载荷用 AF 镜头从不拉伸，因为**不逐帧 overlay、不冻结**；并指出 Muyky 的 `0x047F9E0C + uncached OSD + dsb sy` 已是硬件验证答案；novax9 回复承认自己的 pill/HUD 走独立 VD/vsync 钩子且缓存了 geometry。还确认了固件里第二个 caller `0x0403F7B6` 在 `0x0151` 也存在、是回放路径（他们挂过一次、review 变绿，退回了）——他们的 payload 并不挂它。

### 2.6 novax9 的“未定/矛盾”

1. **`unit==1` == stills？** 只有他们自己的代码这么用；FuchaZ 真机 489 次 apply 全是 `apunit=0`，而 JPEG 确实带了 LUT（`PANA4272` 黑白）→ unit 语义至少不是他们说的那么干净。**不要照抄“只给 unit 1 写签名”**；我们两条 unit 都写，反而更稳。
2. **二进制里还有一个可疑的“第二路径”**：`0x0475D7BE` 会往某对象的 `+0x18C/+0x190/+0x194` 写（指针 `0x047B2274`、签名 `serial|'L'<<24`、`0x4C335800|serial>>24`）并在 `+0x2A` 写 **`0x0C`（CinelikeV / custom-LUT Photo Style id）**。这与 issue #4 说“已放弃 Photo Style 0x0c”表面冲突。**我没能定位这个函数的调用者与对象类型**（可能是死代码/预览/录像支路），标 **未定**，不要据此下结论；但值得我们在自己的镜像上对照 `0x041C7E80` 的 request 布局核一次。
3. **spec §1 的“单漏斗”仍是他们的功能断言**，不是我们镜像上的静态事实（我们 12-12 报告 H1 与它冲突）。FuchaZ 的真机 JPEG 证据支持“单漏斗能到 JPEG”，但**为什么**到 JPEG 仍未解释清楚。

---

## 3. Muyky：最完整的开源配方，但证据是自述

仓库：[Muyky/gx9-film-test](https://github.com/Muyky/gx9-film-test)（3 个 commit：`540a42a` v4.6 12-09 13:50Z；`4291713` v5.2 12-09 15:53Z；`113f381` README 双语气 12-11 13:41+0100）。

### 3.1 写在哪、怎么触发

- **单点调用点钩子**：`poc/gx9_tramp.S:37-52` 的 `gx9_lut_tramp` 替换 `0x0403F31E` 的 `bl 0x0403E990`；入口 `r0=sec`，`push {r4,lr}` → `mov r4,r0` → `bl gx9_lut_before` → `mov r0,r4` → `ldr r12,=0x0403E991` → `blx r12`。
- **写 section**：`poc/gx9_ldr.c:1256-1277`：
  ```c
  sec[0x004] = 0x07;              /* FULL Y+Cb+Cr */
  *(u16*)(sec+0x006) = 0;
  *(u32*)(sec+0x008) = 7;         /* Mode 7 */
  fw_memcpy(sec+0x00c, b->nodes, 729*4);
  *(u32*)(sec+0xb70) = b->sig_lo;
  *(u16*)(sec+0xb74) = b->sig_hi & 0xffff;
  *(u16*)(sec+0xb76) = 0x4c33;
  ```
  关闭时清 `sec[4]` 与 `mode`。**不写 `sec+0`**。
- **`flags=0x07` 的依据**：README 第 24/44/176 行明确写 “`0x0403F31E` 单点 hook，`flags=0x07` 完整启用 Y+Cb+Cr，Live View 与 JPEG 双生效”；但没有给出“0x05 丢 Y”的硬件 A/B 记录。FuchaZ 的独立分析（`out/analysis-lut-section.md` + Flight 2B2/`0x07`）与 novax9 的 spec 都收敛到 `0x07`；novax9 的二进制也证明 0.1.3 从 `0x05` 改成了 `0x07`（A）。所以 **`0x07` 是三家共同结论，但 Muyky 本人没有公开证据链**。

### 3.2 他解决“拍照带 look”了吗？

**代码上解决了“配方”，证据上没有解决“证明”**：

- 他**只挂 `0x0403F31E`**（dispatcher），不挂 `0x0403F7B6`（回放）。所以回放天然不经过他，不需要像 FuchaZ 那样做 LR 分流；novax9 加 `0x3001` 门控属于“保险”，不是必需。
- 他的 `+0xB70` 用单调 32-bit serial（`poc/gx9_ldr.c:506-507`，`sig_lo=(ser&0xFFFFFF)|('L'<<24)`、`sig_hi=0x5800|(ser>>24)`），与 novax9 0.1.3 的签名格式**逐字节相同**（novax9 自己在 #4 里确认“byte-for-byte”）。
- 他声称 Live View + JPEG 双生效、Real-HW Verified（README 第 24/154–159 行），但仓库 **65 个文件里没有任何 `.LOG`/`.JPG`/evidence 目录**。按本文分级只能是 **C**。
- 旁证：novax9 在 spec 的 Credits 里写 “@Muyky hardware-verified the single-funnel grade and the signature”，FuchaZ 在 issue #4 也引用了他。这提高可信度，但仍是**转述**，不是原始证据。

### 3.3 他的 AF 半按闪烁修法到底是什么（更正题干的说法）

题干的“`0x0403F31E` 单点 + SMP cache”不是 AF 修法，是两件不同的事：

| 项 | 是什么 | 在哪 |
|---|---|---|
| `0x0403F31E` 单点 | **LUT apply 钩子**（写 section、调 `0x0403E990`） | `poc/gx9_tramp.S:37-52`、`poc/gx9_ldr.c:1256` |
| SMP cache | **装代码补丁时的跨核同步**：`IRQ_LOCK` + `DCCMVAC` + `ICIALLUIS` + `BPIALLIS` + `DSB` + `ISB` + `IRQ_RESTORE` | `poc/gx9_tramp.S` 的 `gx9_icache_sync_smp`；README 第 23 行 |
| **AF 半按闪烁的真正修法** | HUD **不冻结帧**、不逐帧 overlay 到视频面；在 `0x047F9E0C`（`eglSwapBuffers` 内、GPU 渲染完、翻页前）把预渲染结果写**非缓存 OSD0/OSD1**（`0x19A2C800/0x19DB0800`）+ `dsb sy`；每帧用**当前几何**重画 | `poc/gx9_ldr.c` 的 `gx9_hud_before()`、`poc/gx9_tramp.S:22-35`、README 第 59/191 行 |

FuchaZ 在 issue #6 把机理说透了：AF 半按会让取景分辨率/几何变化；**谁缓存了 `w/h/stride` 谁就拉伸**。Muyky 的 HUD 每帧重画、不抢视频面，所以不拉伸；novax9 的 pill 缓存 geometry，所以拉伸；FuchaZ 自己是冻结帧菜单，不逐帧 overlay，所以也不拉伸。**这不是 LUT 漏斗的 bug。**

### 3.4 证据缺口（引用时注意）

- README 的 “✅ 已实机验证 / Real-HW Verified” 是作者自述；仓库无日志、无 JPEG、无测试记录。
- 他的 HUD/`eglSwapBuffers` 设计是 B 级（源码可读），但“AF 半按零闪烁”是 C 级（只有自述）。
- 他的 `gx9_lut_before()` **每次调用都 `fw_memcpy` 2916 B**，靠 `0x0403E87E` 的签名比较跳过硬件上传；这与 novax9 0.1.3 的“每次拷、签名门控上传”一致，是低风险做法。

---

## 4. FuchaZ：唯一有真机证据链的一家

仓库：[FuchaZ/gx9-firmware-lab](https://github.com/FuchaZ/gx9-firmware-lab)（文档/证据/补丁仓库；源码在兄弟工作树 `gx9-nova-menu`）。**并行队友**，但按任务要求作为独立对象对读。

### 4.1 结构：字段宽度、边界、触发

- `out/analysis-lut-section.md`（[链接](https://github.com/FuchaZ/gx9-firmware-lab/blob/main/out/analysis-lut-section.md)）用**写指令宽度**而不是“常量命中”证明布局：
  - `+0x14E8` 是 `strb`（u8 flags）、`+0x14EA` 是 `strh`（u16 value）、`+0x14EC` 是 `str`（u32 mode）——三连写宽度 1/2/4（第 34–38 行）；
  - `0x8403F70E` 段连续初始化；`0x8403F70C` `strh`；
  - **section 结束 `0x2104 = 0x14E4 + 0xC20`**（第 108–111 行，`0x8403EFC0 movw #0x2104`）；
  - `0x841C7E80` 拍照 builder 开头把 `unit=1`、`flags=0`、`mode=0`，后面 `mode=7`、节点从 `+0x14F0` 开始（第 57–67 行）。
- **触发**：
  - 他们自己线：钩函数入口 `0x0403E990`，`nav_lut_apply_probe()` 用 `lr & ~1` 分类：
    - `0x0403F322/0x8403F322` = dispatcher（取景/拍照）→ `nav_lut_apply_write(sec)`；
    - `0x0403E07A/0x8403E07A` = alternate fixed image（回放/自动回看）→ `sec[4]=0; u16@6=0; mode=0; dcache_clean(sec,0xC20)`，**不写 `sec+0`**。
  - 上游 navv20（我们线吸收的）：两个调用点 `0x0403F31E`（`bl`）与 `0x0403F7B6`（`b.w`）装同一 8B 跳板，relay 按 LR 分流；`0x0403F7B6` 的 `LR=0x0403E07A` 来自 `0x0403F71E` 的 tail-branch。
  - 关键坑：**写后不新增局部变量**（apply hook 栈很小；一次诊断载荷在 apply 里加局部变量导致菜单卡死，见 `out/analysis-lut-playback-guard-2026-12-11.md` §3）。
- **补丁**：`patches/gx9-nova-menu/0012-navv19-transplant-2026-12-11.patch`（navv19 移植，含 `LUT3D_HOOK`/`LUTFLAGS`/双入口）、`0013-our-line-2026-12-12.patch`（navv 线 LUT 强度 + `nav_lut_img.c` 双入口/`APPLY_LUT_FLAGS`/`0x14E4`/`0xB70`）；**0002 不包含 LUT 代码**（只有菜单文案里的 “LUT” 字样），不要把它当 LUT 补丁。

### 4.2 Flight 记录：真机做到哪一步

| Flight | 日期 | 结果 | 证据 |
|---|---|---|---|
| 0 | 12-09 16:51 | 只读探针；判 live 路径 | `<repo>/out/hwlogs/20261209/FLIGHT0-5ec62ebd.NOVAHOLD.LOG` |
| 2A | 12-09 17:53 | 入口钩只读：`apcalls=269`，`apsec=0x0738E50C`（slot 0），dispatcher | `FLIGHT2A-3349ca0a.NOVAHOLD.LOG` |
| 2B | 12-09 18:47 | 写入：`apwrite=171/apwflags=7/apwmode=7`，`apsec` 变 slot 6；取景是否出图待看 | `FLIGHT2B-80352f11.NOVAHOLD.LOG` |
| **2B2** | 12-09 19:08 | **预览出 LUT（橙红→蓝）**；`apwrite=489`；**`PANA4258.JPG` 电脑直读蓝**；`LUTKEEP=1` | `FLIGHT2B2-76bc4bfe.NOVAHOLD.LOG`（[PROGRESS 第 320–343 行](https://github.com/FuchaZ/gx9-firmware-lab/blob/main/PROGRESS.md)） |
| 2B3 / 2B3b | 12-09 19:30 / 21:30 | 2B3 REFUSE（CFG 超 1023B 截断）+ 回放蓝但文件橙；2B3b 修正后 `PANA4261` 蓝桌（当时的表 Cb/Cr 轴写反） | `F2B3-REFUSE-9f20d762.NOVAHOLD.LOG` |
| v4 | 12-09 23:14 | 菜单 + LUT 页闭环；`PANA4272` 高对比黑白；**`apu1=0` 但 JPEG 仍有 LUT** | `MENU-LUT-OK-42da7011.NOVAHOLD.LOG` |
| 回放门控 | 12-11 晚 | **取景有 LUT、回放恢复原色**；`apcalls=1645 apbl=1553 apbw=92 apfix=92` | `out/analysis-lut-playback-guard-2026-12-11.md` |
| LUT 强度 | 12-12 凌晨 | **未上机**（`f6efe704`，234,352 B：强度 0/25/50/75/100 + 统一释放） | `PROGRESS.md` §58 |

**JPEG 证据的三张照片（B 级）**：

- `PANA4258.JPG`（2B2）：电脑直读中心 `(36,114,186)`、底部 `(19,35,58)` → 蓝色，证明 apply 确实烘进了 JPEG；
- `PANA4263.JPG`（修正表）：木桌 `(204,124,9)/(189,102,0)` → 暖橙，证明颜色是对的；
- `PANA4272.JPG`（v4）：高对比黑白，R=G=B，中心 90/90/90，证明 GR-HI 黑白 LUT 也进了 JPEG。
- 注意：这些 JPEG 文件**不在公开仓库**（`out/hwlogs` 的日志在，JPEG 不在），所以是“有详细记录、原始图像需向作者要”的 B 级；引用时保留这个限定。

### 4.3 当前最新状态与边界

- `docs/status/GX9-交接文档-当前状态.md`：当前卡载荷 `f6efe704`（LUT 强度 + 统一释放），**离线全过、未上机**；上一张 `c810662e` 真机过了菜单呼出/隐藏、AF-AE 重开、语言行。
- `out/analysis-lut-playback-guard-2026-12-11.md` 明确写：“拍照 JPEG 直出：本轮未单独在电脑上核对新拍 JPEG 是否仍带 LUT；若发现直出也丢 LUT，说明静态路径同样经过固定图像，需要再加‘拍照 vs 回放’的二级判别。”
- 他们的机身版本字是 **`0x0153`**（`PROGRESS §9`：IDGATE 白名单原来只有 `0x0151/0x0154`，被 `why=0x33` 拒；补 `0x0152/0x0153` 后才过），后来刷到 `0x0154`。**这意味着他们的真机证据不是 stock `0x0151` 上做的**——引用“FuchaZ 在 GX9 1.5 上验证”时要注意版本/地区口径。

### 4.4 可抄的硬细节

1. **字段宽度**：`+4` 只写 1 字节、`+6` 写 2 字节、`+8` 写 4 字节；不要写 u32 flags 把 value 覆盖掉（我们 `lut3d_apply_packed` 是逐字节写，等价且安全）。
2. **section 大小 `0xC20`**：dcache clean 用 `0xC20` 而不是只清 2916 字节，能把签名一起清掉；我们的 relay 已经这么做。
3. **LR 值**：dispatcher `0x0403F322/0x8403F322`；fixed image `0x0403E07A/0x8403E07A`；`lr & ~1` 后比较。
4. **回放路径只清 `flags/value/mode`，绝不写 `sec+0`**；否则下次固件填的 unit 被你覆盖。
5. **写后 `dcache_clean(sec, 0xC20)` 必须带 `dsb sy`**：他们实测只到 DMB 会花屏/绿屏（`PROGRESS §38`）。
6. **apply hook 栈很小**：不要在 hook 里加局部变量（一次诊断载荷因此菜单卡死）。
7. **回放路径的计数**：`apbw` 纯取景时也有 2 次（固定图像池），会临时清空但下一帧 dispatcher 写回，实测无可感知影响。
8. **`apu1` 不能当 still 判据**：`PANA4272` 时 `apu1=0` 但 JPEG 有 LUT。

---

## 5. Mujito：可以抄工具，不能抄结论

实际仓库名是 `Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA`（任务里的 `NAJMAH-GX9` 是库内目录名）。

### 5.1 LUT 相关代码

- `NAJMAH-GX9/src/gx9_hal.h:77-82`：`GX9_LUT3D_SEC=0x14E4`、`FLAGS=0x04`、`VALUE=0x06`、`MODE=0x08`、`NODES_AT=0x0C`、`SIG=0xB70`；文件头第 5 行直接写 “FuchaZ/gx9-firmware-lab (port/gx9_plat.h, port/gx9_lut.h)”。
- `NAJMAH-GX9/src/gx9_hal.c:121-139`：`gx9_hal_apply_lut3d()` 逐节点写 u32、`sec[4]=flags`、`u16@6=0`、`u32@8=7`、签名字节 0..2=serial、byte3='L'、`u16@4=0x5800|serial>>24`、`u16@6=0x4C33`。
- `NAJMAH-GX9/src/gx9_video.c:58-65`：`gx9_lut_inject_cb(sec)` 调 `gx9_hal_apply_lut3d(sec - 0x14E4, ...)`；`gx9_lut_hook_install()` 校验 `0x0403F31E == 0xFB37F7FF`，把 stub 写到 `0x03E9F0CC`，再改 BL。
- `NAJMAH-GX9/src/gx9_lut_stub.S`：`push {r0-r3,r12,lr}` → `blx cb` → `pop` → `bx 0x0403E991`，保留 `r0=sec` 与 `lr=0x0403F323`。
- **只有单点**，不处理 `0x0403F7B6`/回放；不写 unit。

### 5.2 可抄 / 不可抄

- **可抄（工具层）**：
  - `NAJMAH-GX9/tools/gx9_lut_encoder.py` + `test_gx9_lut_encoder.py`：把 2187 字节 6-bit 表编码成 729×u32 Venus 8-sublattice 布局；
  - `NAJMAH-GX9/GX9V15_PRO_PACK.LUT` + `build_ultimate_luts.py`：374 表的 `NOVALUTS.BIN` 打包样例（但表本身可能是上游 NOVA 的，注意 MIT+Commons Clause 许可）；
  - `gx9_bridge.c` 的 film → LUT 表 → `lut9_compose/strength` 组合链（与 NOVA 同族）。
- **不可抄（结论层）**：
  - README 第 18 行明说 “not…tested on a real camera”；第 30 行却写 “Live View + JPEG 3D LUT Injection”，而 `REDDIT_POST.md` 第 17 行又写 “NOT yet photographed on real GX9”。**这是自相矛盾的自述，不能当证据**。
  - 显示架构是**全屏冻结帧**（`gx9_disp.c:1-12`：校验 `0xB5704A40` funnel、把 NOVA 720×480 band 渲染进冻结的 1280×720 前缓冲），与我们 novahold 同型——**菜单开着看不见 LUT**，而且从未上机验证。
  - 许可证污染：仓库声明 CC0，但编译的是 NOVA（MIT + Commons Clause，禁售/需保留版权）。看代码可以，别把许可基线带进来。

---

## 6. 两个专项问题的直接回答

### 6.1 谁解决过“界面占屏导致看不见 LUT”？怎么解决的？

| 家 | 解法 | 关键实现 | 等级 |
|---|---|---|---|
| **Muyky** | **UI 只画 OSD，不拥有视频面**。相机自己的取景面继续被扫描，LUT 由固件施加；HUD 是局部胶囊/卡片/胶卷架，永远不全屏冻结 | `0x047F9E0C`（`eglSwapBuffers` 内、GPU 画完、翻页前）→ 预渲染 buffer 直写**非缓存** `OSD0/OSD1`（`0x19A2C800/0x19DB0800`）+ `dsb sy`；每帧用当前几何 | B 源码 / C 现象 |
| **novax9** | **菜单是 GPU overlay，不冻结/不接管相机取景面**；胶囊/菜单画在独立 display layer（VD/vsync tail），所以相机显示链继续跑、LUT 继续被固件施加 | 菜单由 GPU 跨核合成；AF 框甚至会画到菜单上（说明底层显示未停）；关菜单即见 LUT | B/C（issue #6 作者自述 + limitations 页） |
| **FuchaZ** | **没解决“菜单内预览”**：冻结帧菜单；但 **apply 钩子常驻**，所以退出菜单后取景有 LUT；回放按 LR 分离，不会二次分级 | 冻结帧 + `LUTKEEP`/常驻钩子 + LR 分流 | B（真机） |
| **Mujito** | 没有：全屏冻结帧前缓冲 | `gx9_disp.c` band presenter | B 代码 / 未上机 |
| **我们** | **有设计、未上机**：`navv28` AWAY=1 时不抢屏——swap hook 每次返回 0，不抑制、不改 index、不 `eglWaitClient`、不 compose，相机自己的帧直接上屏；Fn2 点按切“菜单/直通”，长按退出 | `port/gx9/navv28/navanav.c:283-330`；`test_navv28_equiv.py` 14 场景离线等价 | A 源码 / B 离线测试 / **未上机** |

**一句话**：Muyky 和 novax9 是“**别拥有视频面**”派；FuchaZ 是“冻结但钩子常驻”派；我们和 Mujito 目前是“冻结且没常驻”派，navv28 正在改成“可直通”派。

### 6.2 谁解决过“JPEG 带 look”？怎么做的（时序、结构、额外钩子）？

**唯一有可核验证据的是 FuchaZ（B）**；Muyky 同配方但证据是 C；novax9 0.1.3 机制是 A、效果是 C（且有国行反例）。

共同结构（三家一致）：

```
sec = image + 0x14E4
sec[0x04] = 0x07        (u8；不要用 0x05，0x05 丢 Y)
u16 @0x06 = 0
u32 @0x08 = 7
sec[0x0C..0xB6F] = 729 × u32 节点
sec[0xB70..0xB77] = 8B 签名（换 film 必须变；比较器忽略 byte3）
→ 调固件自己的 0x0403E990(sec)
```

**时序**（FuchaZ 真机验证过；novax9 0.1.3 的二进制与自述同向）：

1. **每次 apply 都写**，不要用“mode 已经是 7”做门（novax9 0.1.1 的教训，A 级）。
2. **写后 `dsb sy`，再调 apply**（FuchaZ 实测只到 DMB 会花屏/绿屏；novax9 0.1.3 也是 `dsb sy` 再调）。
3. **换 film 必须换 `+0xB70` 签名**（novax9 0.1.2 无签名 → JPEG 冻结在第一卷，A 级；0.1.3 加签名后自述修好）。
4. **回放路径不要染**：`0x0403F7B6`（`LR=0x0403E07A`）是固定图像/回放；要么不挂它（Muyky），要么挂上后清回原厂（FuchaZ/我们），要么用 `0x05EC0B4C==0x3001` 跳过（novax9）。

**额外钩子？** 没有。三家最终都只动 `0x0403F31E`（或函数入口 `0x0403E990`）一个点。**没有 cmd3 快门钩子、没有 PS 0x0c、没有 0x074F2544、没有第二个编码通路钩子。** novax9 issue #4 里那些“可以试的形状”全部是 0.1.2 之前的假设，0.1.3 的实际 BIN 里没有。

---

## 7. 可抄清单（按优先级，每条都指到文件）

### P0：直接决定“照片带不带”

1. **`flags=0x07`，不要 `0x05`** —— novax9 0.1.0–0.1.2 的 BIN 里是 `movs r0,#5`，0.1.3 才是 `#7`（A，见 §2.2）。我们已是 `0x07`，保持；测试时用**纯亮度反相 LUT**（`reports/lut-jpeg-test-2026-12-12.md` 已备卡）分辨 0x05/0x07，不要用彩色 LUT 凭眼睛。
2. **每次 apply 无条件写 section** —— 反例：novax9 0.1.1 的 `cmp r2,#7; bne skip` 把 LUT 全关（A，`0x0475C40C`）。我们的 `lut3d_apply_packed()` 无条件写，保持。
3. **`+0xB70` 用单调/换表必变的串号** —— Muyky `poc/gx9_ldr.c:506-507`；FuchaZ `nav_lut_img.c` 的 `sig_write()`；novax9 0.1.3 的 `0x0475DB0A–0x0475DB42`。常量签名 = 照片冻结（三家的共同结论）。
4. **写后 `dsb sy` 再调 apply** —— FuchaZ `out/analysis-lut-playback-guard-2026-12-11.md` §3 + `PROGRESS §38`；novax9 0.1.3 `0x0475DB46`。我们 relay 已有，保持。
5. **别照抄“只给 unit 1 写签名”** —— novax9 这么做（A），但 FuchaZ 的 `apu1=0` 且 JPEG 带 LUT（B）说明 unit 语义不干净。我们两条 unit 都写，是更稳的选择；真机上再 A/B。

### P1：少踩坑

6. **回放路径按 LR 分流** —— FuchaZ `out/analysis-lut-playback-guard-2026-12-11.md`：`0x0403E07A/0x8403E07A` 清 `flags/value/mode=0`，不写 `sec+0`；`apfix=92` 真机通过。
7. **apply hook 栈很小** —— 同上 §3：不要在 hook 里加局部变量，否则菜单卡死（FuchaZ 实测）。
8. **装钩前校验三样** —— novax9 0.1.3 的 `"DC-GX9"` + `0x0151` + `0xFB37F7FF`（A；注意它版本不符时是**静默跳过 LUT**，不是拒绝——如果目标机身不是 `0x0151`，会“菜单有、LUT 全无”，这是个很隐蔽的坑）；Muyky 的 `DCCMVAC+ICIALLUIS+BPIALLIS+DSB+ISB`（B）；FuchaZ 的 IDGATE 版本白名单 `0x0151..0x0154`（B）。我们的 IDGATE 已有，注意版本范围覆盖 `0x0153`（FuchaZ 机身就是 `0x0153`）。
9. **section 清理 `0xC20`** —— FuchaZ `analysis-lut-section.md` 第 108–111 行；我们 relay 已清 `0xC20`。
10. **`flags/value/mode` 的宽度** —— `u8 @+4`、`u16 @+6`、`u32 @+8`（FuchaZ 用写指令宽度证明）。逐字节写或 u32 写都可以，但**不要**把 `+4` 写成 u32 后再以为 `+6` 是独立字段（novax9 的 u32 写实际上顺带清了 value，能用；spec 的表格写 u32 flags + u16 value 是重叠的，属文档瑕疵）。

### P2：UI 与“看得见”

11. **不要冻结视频面** —— Muyky `poc/gx9_tramp.S:22-35` + `gx9_hud_before()`：`0x047F9E0C` 在 `eglSwapBuffers` 内写非缓存 OSD + `dsb sy`；novax9 的菜单 overlay 同理（B/C）。我们的 `navv28` AWAY 是同一目标，但用“放行 swap”而不是“画 OSD”（A 源码）。
12. **不要在 UI 里缓存 `w/h/stride` 后一直用** —— novax9 #5 的 AF 拉伸根因（issue #5/#6 + limitations）；FuchaZ 的解法是根本不逐帧 overlay。若我们保留 overlay，AF 半按/模式切换时要重新 latch 几何。
13. **局部 UI 优于全屏** —— Muyky 的 pill/560×124/680×380 三档；novax9 的 pill。我们如果做“菜单内也能看到 LUT”，要么缩小菜单，要么在菜单里开一个“Peek”窗口（上游 NOVA 的 Peek 条思路，见 `reports/upstream-lut-deep-2026-12-12.md`）。

### P3：工具/资料

14. **LUT 打包器**：我们 `tools/gen_lut_bin.py` 已够用；Mujito 的 `gx9_lut_encoder.py` 可做交叉校验（但注意许可）。
15. **374 表包**：Mujito `GX9V15_PRO_PACK.LUT` 可当格式样例；表内容来自上游 NOVA，许可需评估。
16. **回归用例**：FuchaZ 的 `test_lut_pack_order.py`（727/729、轴序、非对称渐变）与我们的反相自检可以合并成“开拍前必跑”。

---

## 8. 他们踩过、而我们还没踩的坑

1. **`0x05` 会“看起来能用”**：novax9 0.1.0–0.1.2 用 0x05 出货，取景有色、只是 Y 被丢；普通人看不出，直到换照片才发现“怎么跟屏幕不一样”。我们不要用彩色 LUT 做验收，用纯亮度反相（我们 12-12 的卡就是干这个的）。
2. **“mode 已经是 7 就不写”会静默关闭整个功能**：novax9 0.1.1 的 A 级根因。我们任何“优化/跳过”都要先用 FuchaZ 的 `apmode=0` 日志假设检验。
3. **没有签名 = 照片冻结在第一卷**：novax9 0.1.2（A）；Muyky/novax9 0.1.3/FuchaZ 都用签名解决。我们已有签名，但要注意**强度档/换表也要换 serial**（FuchaZ 的 `LUTSTR` 带 rung 进 serial，我们 `lut_str_build` 也这么做——保持）。
4. **只到 DMB 不够**：FuchaZ 实测断电重启花屏，补 `dsb sy` 后变绿屏（再查显示路径）；这是“LUT 写完了但硬件没看见”的典型。我们 relay 有 `dsb`，但显示路径的 `dcache_clean(0x0432688C)` 结尾是 DMB——如果我们在 OSD/HUD 上写缓存别名，必须自己补 `dsb sy`（FuchaZ issue #6 第 2 条）。
5. **`apu1`/unit 不是 still 判据**：FuchaZ `PANA4272` 时 `apu1=0` 但 JPEG 黑白。**不要**用“unit==1 才写签名”作为唯一策略；novax9 这么干并自述成功，但我们的真机必须自己验证。
6. **回放二次分级**：FuchaZ 实测回放走 `0x0403E07A`（`apbw` 2→22），不处理会把未调色的回放也套上 LUT。Muyky 因为只挂 `0x0403F31E` 天然绕过；我们挂双点，必须按 LR 分流（已做）。
7. **激活 Photo Style `0x0c` 会污染 review**：novax9 issue #4 的 dead end（review 噪声/黑帧），且 slot 每帧被固件还原（`Sa=0b, D=0`）。**不要**为了“让照片带 look”去开 PS 0x0c；novax9 0.1.3 的 BIN 里虽然有个可疑的 `+0x2A=0x0c` 写点（未定），但主线是漏斗。
8. **`0x074F2544` 是 expander 的每张输出，不是稳定注入点**：novax9 issue #4 已证；写它还会污染 review（共享零余量 buffer）。
9. **“按快门后重新应用”是伪解法**：novax9 在 #4 里提出 cmd3 钩子，0.1.3 实际没用；FuchaZ/Muyky 也都没用。快门钩子既增加时序风险，又解决不了“预览与文件不一致”的根因（签名/缓存）。
10. **地区/版本差异**：novax9 的 LUT 补丁只在版本字 **恰为 `0x0151`** 时安装（不符则静默跳过 LUT、只装键钩子，A）；国行 0.1.3-beta 实测 JPEG 不带；FuchaZ 机身版本 `0x0153`/`0x0154`（B）。我们的 IDGATE 要覆盖 `0x0151..0x0154`，且不要假设“EU 验证过 = 国行一定行”；更别学 novax9 的“版本不符静默跳过”。
11. **卡格式/运维**：macOS exFAT 64GB 卡会误报“卡满”，相机内格式化后正常（issue #2）；“换卡拔电池 30s”不是通用解，IBIS 机型反复重启有硬件风险（Mujito README 的警告，虽是自述，但保守为上）。
12. **许可证**：Mujito 把 NOVA（MIT + Commons Clause）以 CC0 再分发；看它的代码可以，**不要**把它的表/代码直接并进我们的交付物而不做许可评估。
13. **文档会骗人（包括“官方 spec”）**：novax9 的 DEVELOPER 前半段（“stills 从不经过 colour engine，要镜像到 capture”）与 CAPTURE-LUT-SPEC（“单漏斗同时管两者”）并存；我们的 12-12 静态报告也据此提出 H1（拍照链重建 section 覆盖写入）。FuchaZ 的真机 JPEG 证据与“单漏斗”一致、与 H1 表面冲突。**结论：静态调用图不能替代真机；先做反相 LUT 判决实验，再决定要不要加 capture 钩子。** 不要在没做实验前就按 H1 去改 `0x041D0CC4`/`cmd3`——那正是 novax9 走过的弯路。

---

## 9. 我们自己的位置（只描述，不改）

| 项 | 现状 | 证据 |
|---|---|---|
| section 写入 | `image+0x14E4`，flags 0x07/value 0/mode 7/729 节点/签名；不写 unit | `port/gx9/navv28/lut3d_lite.c:100-117`、`lut_hook.c` |
| 触发 | 双调用点 `0x0403F31E`+`0x0403F7B6` 同一 8B 跳板；LR 分流；dispatcher 写、fixed image 清原厂 | `port/gx9/navv28/lut_relay.S:1-34`、`README.md:39-41` |
| 屏障 | 内联 DCCMVAC + `dsb sy`，清 `0xC20` | `lut_relay.S:186-198` |
| 默认开关 | `LUTHOOK=0`；即使 `LUTHOOK=1`，`LUTSTR=0` 也是恒等表（= 无 LUT）——**测试时必须 `LUTSTR=4`** | `README.md:39-41,57-60`；`reports/lut-jpeg-test-2026-12-12.md` §0 |
| 取景可见 | 未证：navv26 类载荷按住屏幕期间是冻结帧+菜单，LCD 不是实时取景；`navv28` AWAY 已实现直通，未上机 | `navanav.c:283-330`、`reports/lut-jpeg-test-2026-12-12.md` §0 前提 1 |
| 照片带 look | 未证：反相 LUT 卡已备（`NOVALUT.BIN` 2948 B / `sha256=6cbcb8ad…9408`），未拍 | `reports/lut-jpeg-test-2026-12-12.md` |
| 真机 | LUT 链路 0 次；`out/hwlogs` 里没有任何 `apcalls`/`lutapply` 字段 | 本机 `out/hwlogs/**` 检索 |

**下一步建议（不改代码，仅给 lead 排序）**：

1. **先拍反相 LUT 判决卡**（`LUTSTR=4`、`LUTHOOK=1`），按 `reports/lut-jpeg-test-2026-12-12.md` 的“镜像相关”判据读 JPEG；这一步同时回答“照片带不带”和“0x05/0x07”两个问题。
2. **再开 `navv28` AWAY=1**，看取景是否实时出现 LUT（不抢屏）；如果 AWAY 下 LUT 不出现，说明我们的 apply 钩子/签名还有问题，与“菜单占屏”无关。
3. **把 novax9 0.1.3 的“save/restore flags/mode”当 A/B 变量**：我们现在 dispatcher 路径不还原；如果真机上出现 review/编码侧异常，先试还原（novax9 的做法），再试 FuchaZ 的“不还原 + 只清回放”。
4. **不要**在判决实验之前加 `cmd3`/`0x041D0CC4` 钩子；novax9 的 25 个卡构建和 8 个死胡同已经替我们试过了。

---

## 10. 引用与本地路径

**novax9**

- 仓库：https://github.com/hoangphi01/novax9
- spec：https://github.com/hoangphi01/novax9/blob/main/docs/CAPTURE-LUT-SPEC.md（§1 第 13–16 行、§2 第 26–38 行、§3 第 41–63 行、§5 第 71–91 行、§6 第 93–103 行）
- DEVELOPER：https://github.com/hoangphi01/novax9/blob/main/docs/DEVELOPER.md（第 90 行起 “FIXED in 0.1.3”；前半段旧叙事）
- issues：#2 https://github.com/hoangphi01/novax9/issues/2 ・#3 …/3 ・#4 …/4 ・#5 …/5 ・#6 …/6
- v0.1.3 release：https://github.com/hoangphi01/novax9/releases/tag/v0.1.3
- 发布 BIN（本文反汇编对象）：
  - https://github.com/hoangphi01/novax9/releases/download/v0.1.0/GX9LDR.BIN
  - https://github.com/hoangphi01/novax9/releases/download/v0.1.1/GX9LDR.BIN
  - https://github.com/hoangphi01/novax9/releases/download/v0.1.2/GX9LDR.BIN
  - https://github.com/hoangphi01/novax9/releases/download/v0.1.3/GX9LDR.BIN
- 版本哈希见 §2.2 表。

**Muyky**

- 仓库：https://github.com/Muyky/gx9-film-test
- 代码：https://github.com/Muyky/gx9-film-test/blob/main/poc/gx9_ldr.c（`gx9_lut_before` 第 1256–1277 行；签名第 506–507 行）
- 跳板：https://github.com/Muyky/gx9-film-test/blob/main/poc/gx9_tramp.S（LUT 第 37–52 行；HUD 第 22–35 行）
- README：https://github.com/Muyky/gx9-film-test/blob/main/README.md（第 24/44/59/154–159/176/191 行）

**FuchaZ**

- 仓库：https://github.com/FuchaZ/gx9-firmware-lab
- 进度/日志：https://github.com/FuchaZ/gx9-firmware-lab/blob/main/PROGRESS.md（F2B2 第 320–343 行；2B3b 第 404–413 行；LUT 修正 第 444–466 行；回放门控 第 1154–1167 行；最新 第 2132–2200 行）
- section 逐字段：https://github.com/FuchaZ/gx9-firmware-lab/blob/main/out/analysis-lut-section.md
- 回放门控：https://github.com/FuchaZ/gx9-firmware-lab/blob/main/out/analysis-lut-playback-guard-2026-12-11.md
- 真机日志：`<repo>/out/hwlogs/20261209/FLIGHT2A-3349ca0a.NOVAHOLD.LOG`、`FLIGHT2B-80352f11.NOVAHOLD.LOG`、`FLIGHT2B2-76bc4bfe.NOVAHOLD.LOG`、`LUT-FIX-cef15d2a.NOVAHOLD.LOG`、`MENU-LUT-OK-42da7011.NOVAHOLD.LOG`
- 补丁：https://github.com/FuchaZ/gx9-firmware-lab/tree/main/patches/gx9-nova-menu（0012 navv19 移植、0013 我们线 12-12；0002 不含 LUT 代码）

**Mujito**

- 仓库：https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA
- README（未上机声明第 18 行；LUT 声称第 30 行）：https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA/blob/main/README.md
- LUT 写入：`NAJMAH-GX9/src/gx9_hal.c:121-139`、`NAJMAH-GX9/src/gx9_hal.h:77-82`
- 钩子：`NAJMAH-GX9/src/gx9_video.c:58-65`、`NAJMAH-GX9/src/gx9_lut_stub.S`
- 全屏冻结：`NAJMAH-GX9/src/gx9_disp.c:1-12`

**我们（本地）**

- `reports/lut-capture-2026-12-12.md`（spec 逐条核对 + 拍照链静态分析 H1–H4）
- `reports/lut-jpeg-test-2026-12-12.md`（反相 LUT 判决实验设计与卡）
- `port/gx9/navv28/lut_relay.S`、`port/gx9/navv28/lut3d_lite.c`、`port/gx9/navv28/lut_hook.c`
- `port/gx9/navv28/navanav.c:283-330`（AWAY）
- `port/gx9/navv28/test_navv28_equiv.py`（AWAY=0 等价 14 场景）
- `port/gx9/navv28/README.md:39-41,57-60`（LUTHOOK/LUTSTR 用法）
- `out/hwlogs/**`（无 LUT 真机记录）
