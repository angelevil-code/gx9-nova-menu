# Ghidra 无头反编译环境（NOVA-GX9）

> 日期：2026-12-05 · 主机：Windows 10.0.19045 + MSYS bash · Python 3.14.3 · 16 核 / 34 GB
> 相关文件：`tools/ghidra/`（安装 + 脚本）、`out/ghidra/`（导出物）、本报告
> 只读输入：`out/gx80_dec/03_program.bin`、`out/gx9_dec/03_program.bin`（本报告未改动它们）
> 关联台账：`T05`（GX9 地址映射），本报告是它的输入之一

## 0. 结论先看

| 问题 | 结论 |
|---|---|
| Ghidra 可用吗 | **可用**。`Ghidra 12.1.4 PUBLIC` + `Microsoft OpenJDK 21.0.13.1`，`analyzeHeadless` 跑通 |
| 任务要求 11.x 呢 | **没装上**。GitHub release 资产被限速到 20–50 KB/s（ETA >7 h），5 个镜像/4 路并发分片全部无效；改用本机已有的**官方 12.1.4**（§1） |
| GX80 导出 | **21,216 个函数**，反编译成功 21,212（99.98%） |
| GX9 导出 | **19,186 个函数**（基址 0x04000000）/ **21,971 个**（基址 0x03E80000，推荐，§5） |
| 反编译质量 | 好。SDK 函数能反出可读的 C，跨镜像同构；抽样 5 个见 §4（含 1 个失败样本） |
| 基址 | ⚠️ 任务书写 GX9 = `0x04000000`，**项目自己实测是 `0x03E80000`**；两者都导出了，见 §5 |
| 独立交叉验证 | 报告里 8 个已知 GX9 SDK 地址，**7 个精确落在 Ghidra 找到的函数入口上** |
| 跨镜像自动配对 | 新增 `xmatch.py`：**5,937 个 GX80 函数 1:1 唯一配对**到 GX9（28.0%），且独立复现了 `fs_read/fs_write/fs_close` 三个已知答案 |

---

## 1. 安装

### 1.1 JDK 21 —— 一次成功

本机**完全没有** java（`java -version` → command not found，`JAVA_HOME` 未设，`Program Files` 下无任何 JDK/JRE）。装的是 Microsoft OpenJDK（走 Azure CDN，不经 GitHub）：

| 项 | 值 |
|---|---|
| 来源 | `https://aka.ms/download-jdk/microsoft-jdk-21-windows-x64.zip`（301→`download.visualstudio.microsoft.com`） |
| 大小 | 202,060,375 B（与 `Content-Length` 完全一致） |
| 耗时 | 115 s，**1.75 MB/s** |
| sha256 | `206e1fff36e6651cf3317901f185b66e755b4a4cbac916260b3595444deb5452` |
| 落地 | `tools/ghidra/jdk/`（330 MB，解压 1.4 s） |
| 验证 | `java version "21.0.13.1" 2026-11-17 LTS` / `javac 21.0.13.1` |

选择理由：纯 zip 解压即用、不需要 UAC（本会话审批被禁用）、版本正好是 Ghidra 11/12 都要求的 JDK 21。

### 1.2 Ghidra 11.x —— 三次尝试，全部失败

目标：`Ghidra_11.4.3_build` / `ghidra_11.4.3_PUBLIC_20251203.zip`，**456,551,841 B**，
GitHub release 正文公布的 sha256 = `b22a8baebb14339f19903c54363ba7e01781930cc43ab430539aabce0d58547a`。

| # | 方案 | 结果 |
|---|---|---|
| 1 | GitHub release 直链 | **前期可用后塌方**。首个 1 MB range 测试 `206 / 285 KB/s`；随后降到 **20–50 KB/s**，24 分钟只下到 **29,945,856 B（6.6%）**，ETA >7 h。与 `reports/toolchain.md` 记的装 LLVM 时 `Empty reply` 同源（`release-assets.githubusercontent.com`） |
| 2 | `ghfast.top` 前缀镜像（装 LLVM 时成功过的那个） | **403 Forbidden**（nginx，连 1 字节都不给） |
| 3 | 其它镜像 `gh-proxy.com` / `ghproxy.net` / `gh.llkk.cc` / `github.moeyy.xyz` | `gh-proxy.com` 能通但只有 **220 KB/s**（比直连还慢）；其余三个 `http=000`（连不上/超时） |
| 4 | 不用镜像，改**多连接分片**（`curl -r` 8 路并发，每路 8 MB） | **无效**。45 s 内聚合也只有 ~300 KB/s → 限速是**端到端总量**，不是单连接，分片救不了 |

> 尝试记录：`curl -I` 对 release 直链返回 302 且跳转正常，说明不是 DNS/证书问题，就是资产带宽被掐。
> 中途 `job_kill` 掉下载任务，保留的 29,945,856 B 分片已删除（半截 zip 无用）。

**结论：11.x 没装成，原因写在这里，不假装成功。**

### 1.3 最终方案：用本机已有的官方 Ghidra 12.1.4

本机 `_install/ca/.../CraftAnythingData/engines/ghidra/ghidra_12.1.4_PUBLIC` 已有一份**完整的官方 PUBLIC 发行版**
（CraftAnything 便携版自带）。核对后直接复制进 `tools/ghidra/`：

| 核对项 | 值 | 说明 |
|---|---|---|
| `Ghidra/application.properties` → `application.version` | `12.1.4` | |
| `application.build.date` | `2026-Sep-21 1613 UTC` | 官方构建日期 |
| `application.revision.ghidra` | `8b6bbb857accdfa20dc5b2f5dea471178c2e9fbc` | 上游 commit，可对 GitHub tag |
| `application.java.min` | `21` | 正好匹配 §1.1 的 JDK 21 |
| 复制 | 876 MB，**4.2 s** | 落地 `tools/ghidra/ghidra_12.1.4_PUBLIC/` |

**与任务要求 11.x 的差异**：12.1.4 是 11.x 之后的下一个稳定线，ARM/Thumb-2 反编译后端同一套，
`analyzeHeadless` 参数、`DecompInterface`/`FunctionManager` API 与 11.x 一致；
参考脚本 `nova-work/g9/tools/ghidra/*.java` 本身就是按 Ghidra 12.x 写的（注释里写 "Ghidra 12.2"）。
所以这套环境对"导入 .bin → 导出反编译"没有能力缺口，**只有版本号与任务书不同**。

### 1.4 一处必须改的配置

复制过来的 `support/launch.properties` 里带着原宿主的硬编码：

```
JAVA_HOME_OVERRIDE=D:/deepseek-harness/default-workspace/_install/ca/.../engines/jdk/jdk-21.0.12.1+1
```

已改成 `D:/deepseek-harness/default-workspace/nova-gx9/tools/ghidra/jdk`，否则 `tools/ghidra/` 不自包含、
挪走就起不来。这是本次安装**唯一**改动的 Ghidra 内部文件。

### 1.5 版本与路径

| 件 | 版本 | 路径 | 体积 |
|---|---|---|---|
| JDK | Microsoft OpenJDK 21.0.13.1 LTS | `tools/ghidra/jdk/` | 330 MB |
| Ghidra | 12.1.4 PUBLIC | `tools/ghidra/ghidra_12.1.4_PUBLIC/` | 876 MB |
| JDK zip（留存备重装） | 202,060,375 B | `tools/ghidra/downloads/` | 193 MB |

---

## 2. 脚本与命令

### 2.1 三个脚本

| 文件 | 作用 |
|---|---|
| `tools/ghidra/import.sh` | 唯一入口：导入 `.bin` → 播种入口 → 自动分析 → 导出 |
| `tools/ghidra/scripts/NovaSeedEntries.java` | **preScript**，分析前种入 ARM 向量/启动桩 + Thumb 入口（`T:` 前缀强制 Thumb 解码） |
| `tools/ghidra/scripts/NovaExportDecomp.java` | **postScript**，逐函数反编译 + 写索引 |
| `tools/ghidra/xmatch.py` | 跨镜像配对（§6），吃上面的导出物 |
| `tools/ghidra/env.sh` | 导出 `JAVA_HOME` / `GHIDRA_HOME` / `GHIDRA_HEADLESS_MAXMEM` |

`import.sh` 实际执行的 `analyzeHeadless`：

```sh
analyzeHeadless out/ghidra/_proj/<image> nova_<image> \
  -import <bin> -processor ARM:LE:32:v7 \
  -loader BinaryLoader -loader-baseAddr <base> \
  -preScript  NovaSeedEntries.java <base> <stub> T:<thumb> \
  -postScript NovaExportDecomp.java out/ghidra/<image> <image> <base> <sha256> <bin> 45 \
  -scriptPath tools/ghidra/scripts -max-cpu 8 \
  -analysisTimeoutPerFile 7200 -overwrite \
  -log out/ghidra/<image>/ghidra.log -scriptlog out/ghidra/<image>/script.log
```

### 2.2 两条正式命令

```sh
# GX80 V1.3，链接基址 0x20000：ARM 启动桩在 +0x88，+0x90 起是 Thumb
tools/ghidra/import.sh gx80 out/gx80_dec/03_program.bin \
    0x20000 0x20000 0x20088 T:0x20090

# GX9 V1.5：任务书给的 0x04000000
tools/ghidra/import.sh gx9  out/gx9_dec/03_program.bin \
    0x04000000 0x04000000 0x0400008c T:0x04000094

# GX9 V1.5：项目实测的 0x03E80000（推荐，见 §5）
tools/ghidra/import.sh gx9_b3e8 out/gx9_dec/03_program.bin \
    0x03E80000 0x03E80000 0x03E8008c T:0x03E80094
```

### 2.3 输出格式

`out/ghidra/<image>/`：

| 文件 | 内容 |
|---|---|
| `<addr>.c` | 每函数一个 C 文件（如 `0031795c.c`），头部带地址/大小/调用者数 |
| `functions.json` | 索引：`addr / name / size / callers / callees[] / externals[] / strings[] / decompiled / warnings / external / thunk / c_file` |
| `functions.tsv` | 同上的 TSV，`awk`/`grep` 友好 |
| `edges.tsv` | 调用图 `caller_addr ⇥ callee_addr` |
| `summary.json` | 计数与反编译耗时 |
| `ghidra.log` / `script.log` | 全量日志 |

> 播种脚本在 `0x20088` 这类"8 字节 ARM 桩"上会先 `disassemble` 再建函数；
> 若该地址已被 ARM `BLX` 的上下文注解占用，写 `TMode` 会抛 `ContextChangeException`，
> 脚本现在会捕获并保留既有 TMode（日志里能看到 `keeping its TMode`）。

---

## 3. 运行结果与耗时

三个镜像**并行**跑（16 核，各 `-max-cpu 8`、6 GB 堆，所以下面的时间是"三个进程互相抢核"下的真实值）：

| image | 基址 | 函数数 | 反编译成功 | 带 WARNING | 分析 | 导出 C | 端到端 |
|---|---|---|---|---|---|---|---|
| `gx80` | `0x00020000` | **21,216** | 21,212（99.98%） | 1,081（5.1%） | 285 s | 255 s | **551 s** |
| `gx9` | `0x04000000` | **19,186** | 19,183（99.98%） | 750（3.9%） | 241 s | 270 s | **522 s** |
| `gx9_b3e8` | `0x03E80000` | **21,971** | 21,968（99.98%） | 917（4.2%） | 263 s | 274 s | **545 s** |

其它统计：

| 指标 | gx80 | gx9 | gx9_b3e8 |
|---|---|---|---|
| `.c` 文件数 | 21,212 | 19,183 | 21,968 |
| `functions.json` | 5.2 MB | 4.8 MB | 5.5 MB |
| 调用图边 | 57,869 | 54,867 | 62,443 |
| 函数体中位大小 | 54 B | 56 B | 54 B |
| thunk | 595 | 286 | 375 |
| 引用到字符串的函数 | 549（2.6%） | 425（2.2%） | 502（2.3%） |
| 目录体积 | 100 MB | 90 MB | 103 MB |

**没反编译成功的 7 个**（如实列出，不是坏在环境上）：

| image | 地址 | 大小 | 原因 |
|---|---|---|---|
| gx80 | `0x00022094` | 25,254 B | 45 s 超时（分析把一大片代码并成了一个函数） |
| gx80 | `0x002917fc` | 520 B | `Decompiler process died` |
| gx80 | `0x002ccd3e` | 142 B | `Conditional execution: Illegal op in iblock` |
| gx80 | `0x000207b4` | 272 B | `memory range beyond end of address space` |
| gx9 | `0x040e0144` | 27,538 B | 45 s 超时 |
| gx9 | `0x041f746c` | 148 B | `Illegal op in iblock` |
| gx9 | `0x0442703a` | 530 B | `Decompiler process died` |

占 0.02%。要补：把 `NOVA_DECOMP_TIMEOUT` 提到 120 再单独重跑这几个
（模板见 `nova-work/g9/tools/ghidra/G9RetryFunction.java` 的"单函数重试"写法）。

---

## 4. 反编译质量抽样（5 个函数）

### ① / ② 同一个 `fs_read`，两个镜像 —— 最强的一组证据

GX80 `0x0031795c`（62 B）与 GX9 `0x04209bea`（62 B）**反编译出来逐行同构**，只有地址不同：

```c
/* GX80 0x0031795c, size=62 */
int FUN_0031795c(int param_1,undefined4 param_2,int param_3,undefined4 param_4)
{
  if (*(char *)(param_1 + 4) == '\0') {
    local_10 = DAT_00317b24 + 4;                 /* errno: -4 */
  }
  else if (*(char *)(param_1 + 5) == '\0') {
    local_10 = DAT_00317b24 + 5;                 /* errno: -5 */
  }
  else {
    ...
    iVar1 = FUN_002b9e4c(*(undefined4 *)(param_1 + 0x14),param_2,param_3,&local_10,0,puVar2);
    if (iVar1 != 0) local_10 = DAT_00317b24 + 10; /* errno: -10 */
  }
  return local_10;
}
```

```c
/* GX9 0x04209bea, size=62 —— 结构完全一致，只有被调函数与常量池地址不同 */
int FUN_04209bea(int param_1,undefined4 param_2,int param_3,undefined4 param_4)
{
  if (*(char *)(param_1 + 4) == '\0') {
    local_10 = DAT_04209db4 + 4;
  }
  ...
    iVar1 = FUN_04178928(*(undefined4 *)(param_1 + 0x14),param_2,param_3,&local_10,0,puVar2);
    if (iVar1 != 0) local_10 = DAT_04209db4 + 10;
```

判读：`param_1+4`/`+5` 是文件句柄状态字节，返回值是负数 errno（`DAT_…` 是那个 -1 起始的 errno 表基址），
`FUN_…9e4c`/`FUN_…8928` 是底层读实现。**这就是"跨镜像同构"的可读证据**，也是 §6 自动配对的原理。

### ③ GX9 `chg_pri` `0x0420a77c`（382 B，37 个调用者，枢纽函数）

```c
undefined4 FUN_0420a77c(int param_1,uint param_2,undefined4 param_3,undefined4 param_4)
{
  uVar7 = 0;
  if (((param_1 < 0) || (*DAT_0420a8fc < param_1)) || (0x7ffe < param_1)) {
    uVar7 = 0xffffffee;            /* T-Kernel E_ID (-18) */
  }
  else if ((param_2 == 0) || (param_2 - 1 < 0x1ff)) {
    ...
    if (*(int *)(iVar2 + 0xec) == 0x10) uVar7 = 0xffffffd7;
```

判读：参数校验 + 一组负错误码（`0xffffffee` = **-18**，与 μT-Kernel 的 `E_ID` 吻合；
`0xffffffd6` = -42、`0xffffffd7` = -41 是同族负错误码），说明这是 RTOS 层的 `chg_pri`。
**语义一眼可认**，人工复核成本很低。（具体错误码命名我没有权威表，报告里只按数值引用。）

### ④ GX80 `fs_open` `0x00317850`（220 B）

```c
int FUN_00317850(undefined4 *param_1,int param_2,int param_3,int param_4)
{
  if (param_2 == 0) { iVar7 = DAT_00317b24 + 1; }
  else {
    if (param_3 == 0) uVar5 = 0;
    else if (param_3 == 1) uVar5 = 1;
    else if (param_3 == 2) uVar5 = 2;
    else { if (param_3 != 3) return DAT_00317b24; uVar5 = 3; }
```

判读：`param_3` 的 0/1/2/3 四分支是 open mode 的枚举校验，分支结构完整、无残留 goto。

### ⑤ 失败样本：GX80 启动桩 `0x00020088`（8 B）—— 不要信这一条

```c
/* 0x00020088, size=8 bytes —— 但整个文件 33 行，函数体明显超出 8 字节 */
void nova_arm_20088(void)
{
  nova_thumb_20090();
  FUN_000201cc();
  iVar1 = DAT_000200bc;          /* 以下其实是 0x20090 的 Thumb 代码被顺延进来 */
  puVar3 = (undefined4 *)((int)&DAT_000200bc + DAT_000200bc);
  ...
  /* WARNING: Could not recover jumptable at 0x000200ba. Too many branches */
```

**为什么坏**：`0x20088` 是两条 ARM `BLX` 的 shim，第二条 `BLX` 是尾调用、其后的字节是字面量池；
Ghidra 按"落穿"继续解码，把 `0x20090` 的 Thumb 代码当成 ARM 顺延进来。
`size=8` 与 33 行 C 自相矛盾 —— **这是判断"某条输出能不能信"的实用信号**。

**结论**：`size` 和 `callers` 一致的函数可信；`size` 很小但 C 很长的，一律当分析伪影，人工过一遍。
这类伪影最容易出现在镜像头部（向量表/字面量池区）和数据区边缘 —— 这是"遇到就查"的规则，
不是"已经统计过的分布"（本次没有按区段统计伪影数量）。

---

## 5. ⚠️ 基址分歧：任务书 0x04000000 vs 项目实测 0x03E80000

任务书写 GX9 链接基址 `0x04000000`；但**项目自己的** `reports/gx9-mapping-status.md` §2 实测为
`0x03E80000`，证据是 4 个公开研究给出的 GX9 地址（open `0x0409a0a5`、read `0x03fef621`、
close `0x04098137`、ECDSA `0x0402b82a`）各取 8 字节在 `out/gx9_dec/03_program.bin` 里唯一命中，
且 `地址 − 文件偏移` 四条全等于 `0x3E80000`。

两个基址我都导出了，让数据说话：

### 5.1 用已知的 8 个 SDK 地址验证（报告 §3.5 的表）

| 符号 | 报告地址 | 在 `gx9_b3e8`（0x03E80000） | 在 `gx9`（0x04000000，需 +0x180000） |
|---|---|---|---|
| `fs_read` | `0x04209bea` | ✅ `FUN_04209bea` 62 B | ✅ 对应 `0x04389bea` 62 B |
| `fs_write` | `0x04209c28` | ✅ 60 B | ✅ `0x04389c28` 60 B |
| `fs_close` | `0x04209bdc` | ✅ 14 B | ✅ `0x04389bdc` 14 B |
| `sys_ticks` | `0x04079ce8` | ✅ 18 B | ✅ `0x041f9ce8` 18 B |
| `chg_pri` | `0x0420a77c` | ✅ 382 B / 37 callers | ✅ `0x0438a77c` 382 B |
| `fs_open` | `0x04209a2c` | ✅ 222 B | ✅ `0x04389a2c` 222 B |
| `indicator_set` | `0x0412c6de` | ✅ 178 B | ✅ `0x042ac6de` 178 B |
| `acre_tsk` | `0x03fc281e` | ⚠️ 不是入口 | ⚠️ 不是入口 |

**7/8 精确命中函数入口**，且**两边函数大小逐字节相同**（62/60/14/18/382/222/178）。
这一条独立地证明了：① 报告测的 `0x3E80000` 是对的；② Ghidra 找到的函数边界是**真边界**。

`acre_tsk` 的例外也有解释：`0x03fc281e` 正好落在函数 `0x03fc27f6`（40 B）的**结尾**（+40），
而报告给 `acre_tsk` 的相似度本来就只有 0.968（其余是 1.000）——是报告那个地址偏了，不是 Ghidra 漏了。

> 顺带发现一处**基址混用**，建议 lead 顺手改掉：`reports/gx9-mapping-status.md` §3.5 末尾写
> "四个文件 API 落在 `0x4209a2c..0x4389c64` 的连续区块里" —— 上界 `0x4389c64` 是 `0x4209c64`
> **再用 `0x04000000` 基址加了一次 0x180000** 的结果，与同表下界 `0x4209a2c`（`0x03E80000` 口径）不是一个坐标系。
> 以表里的逐条地址为准，那句区间应写 `0x4209a2c..0x4209c64`。

### 5.2 两个基址的恢复效果对比

| | `0x04000000`（任务书） | `0x03E80000`（项目实测） |
|---|---|---|
| 函数数 | 19,186 | **21,971**（+2,785） |
| 与 GX80 同构的函数体 | 7,530（39.3%） | **8,785（40.0%）** |
| `xmatch` 唯一 1:1 配对（GX80 侧） | 4,111 | **4,617** |
| 已知 SDK 锚点 | 需整体 +0x180000 才能对上 | 直接对上 |

**建议：GX9 一律用 `0x03E80000`。** 基址影响的不只是显示地址——Ghidra 的指针/字面量分析依赖
"这个立即数落在镜像内还是镜像外"，基址错了会少认 2,785 个函数、少认 1,255 个同构体。
`out/ghidra/gx9_b3e8/` 是**推荐使用**的那份；`out/ghidra/gx9/` 保留是为了遵守任务书的原始参数、并作为上面的对照。

---

## 6. 这套东西怎么帮我们做函数匹配

### 6.1 已经量化出来的结果（不是设想，是跑过的）

`tools/ghidra/xmatch.py` 在 `gx80` ↔ `gx9_b3e8` 上：

```
xmatch: out/ghidra/gx80 21212 functions | out/ghidra/gx9_b3e8 21968 functions
xmatch: exact-unique=5937 exact-multi-groups=408 string-candidates=119 rows=50202
        -> 5937/21212 source functions pinned 1:1 (28.0%)
```

- **5,937** 个 GX80 函数被**唯一**配到 GX9 函数（归一化 C 完全一致 + 函数大小一致 + 两边都唯一）；
- **408** 组是"一对多/多对多"，工具标成 `exact-multi` 交给人判断，不硬猜；
- **119** 个是"body 不同但字符串引用集合 + 大小相同"的候选。
- 输出：`out/ghidra/xmatch_gx80_gx9.tsv`（50,202 行，`class / src_addr / dst_addr / size / evidence`）。

**它独立复现了报告里的已知答案**：

```
exact  0x0031794e (14B) -> 0x04209bdc   # fs_close  ✔ 与报告一致
exact  0x0031795c (62B) -> 0x04209bea   # fs_read   ✔ 与报告一致
exact  0x0031799a (60B) -> 0x04209c28   # fs_write  ✔ 与报告一致
```

这三对是**报告用完全不同的方法（指令 token 序列）算出来的**，两边对上 = 交叉验证成立。

### 6.2 具体建议（按性价比排序）

**建议 1（立刻能做，最高性价比）：把 261 个 `program_code` 地址先"落到函数上"。**
现在上游 917 个地址里 261 个是 GX80 program 段地址。第一步不是找等价函数，而是问
"这个地址是不是某个函数的入口？"——用 `functions.tsv` 一秒判：

```sh
# 是不是入口
awk -F'\t' '$1=="0031795c"' out/ghidra/gx80/functions.tsv
# 落在哪个函数里（不是入口时，看它属于谁）
python - <<'PY'
import csv,bisect
rows=list(csv.DictReader(open('out/ghidra/gx80/functions.tsv'),delimiter='\t'))
starts=[int(r['addr'],16) for r in rows]
t=0x31795c; i=bisect.bisect_right(starts,t)-1
print(rows[i]['addr'], rows[i]['name'], 'size', rows[i]['size'], 'delta', t-starts[i])
PY
```

**这一步本身就有产出**：哪些地址是"函数入口"（可以直接用 §6.1 的配对表）、哪些是"函数中间"
（说明 NOVA 的 hook 站点是函数内偏移，必须做函数内相对定位，不能按函数入口换算）。
建议把这 261 个地址逐个归类成 `entry / inner(delta) / data / unknown` 写进 `T05`。

**建议 2（承接 6.1）：把 `xmatch` 的 5,937 对当"骨架"，只对剩下的做人工/模糊匹配。**
先把 5,937 对唯一的当已定；对 `exact-multi`（408 组）用 `strings` + `callers` 消歧；
剩下的大头再交给 `kit/mapgen.py` 的 token 相似度或人工。这样人工量从 21k 降到可控范围。

**建议 3：用"调用图位置"当第二重证据，而不是只用代码长得像。**
`edges.tsv` 给了完整调用图。同一个函数在两个镜像里，**调用者数量、被调用者数量、在枢纽排序里的名次**
应当一致。实测枢纽排序高度吻合：

| GX80 | callers | GX9（b3e8） | callers | `xmatch` |
|---|---|---|---|---|
| `0x00034fc4`（124 B） | 677 | `0x041b4d0c`（124 B） | 786 | ✅ exact |
| `0x00034ce8`（80 B） | 640 | `0x041b4cb8`（80 B） | 679 | ✅ exact |
| `0x002bd1c0`（48 B） | 793 | `0x0426570a`（48 B） | 858 | 未进 exact 组（大小一致但 body 不同），需人工看 |

> 注意：同一份 GX9 二进制在 `0x04000000` 那次导出里，这三条枢纽的 caller 数是 699/610/824，
> 在 `0x03E80000` 这次是 786/679/858 —— **调用计数随分析质量变化**，跨镜像比"名次"比比"绝对值"可靠。

**建议 4：`externals` 字段目前基本是空的（0 条），这是预期。**
扁平 `.bin` 没有导入表，所有调用都在镜像内解析，所以"调用的外部符号"这一列看不到东西。
真正的"外部依赖"要退化成两种信号：① 调用落在镜像外地址的指令；② 硬件 MMIO 常量（如 `0x1000_0000` 段）。
如果确认要这一列有意义，需要额外喂一个内存映射/符号表（`port/gx9/gx9_memspec` 里已有 MMIO 区段），
那属于下一轮工作。

**建议 5：想更省人工，可以用 Ghidra 自带的 Version Tracking / BSim。**
12.1.4 自带 `-process` 版本跟踪和 BSim 相似度检索，对"同源代码不同编译"比纯文本 hash 更鲁棒。
但那需要先在 Ghidra GUI 里建版本跟踪会话（headless 也能做，配置更重），
在 §6.1 已经有 28% 唯一配对的前提下，**性价比不如先把剩下的人工过一遍**。

### 6.3 下一步可以直接跑的命令

```sh
# 1) 重建环境（换了机器只做一次）
. tools/ghidra/env.sh

# 2) 重新导出（约 9 分钟/镜像；已导出的可跳过）
tools/ghidra/import.sh gx80    out/gx80_dec/03_program.bin 0x20000    0x20000    0x20088    T:0x20090
tools/ghidra/import.sh gx9_b3e8 out/gx9_dec/03_program.bin 0x03E80000 0x03E80000 0x03E8008c T:0x03E80094

# 3) 跨镜像配对（约 40 秒）
python tools/ghidra/xmatch.py out/ghidra/gx80 out/ghidra/gx9_b3e8 -o out/ghidra/xmatch_gx80_gx9.tsv

# 4) 查某个地址的等价函数 / 看它的 C
grep -P '^exact\t0x0031795c' out/ghidra/xmatch_gx80_gx9.tsv
sed -n '1,40p' out/ghidra/gx9_b3e8/04209bea.c

# 5) 按调用者数找枢纽函数（跨镜像对照用）
sort -t$'\t' -k4,4nr out/ghidra/gx9_b3e8/functions.tsv | head -20
```

---

## 7. 已知局限（别把这些当成结论）

1. **字面量池没标数据**。原始 `.bin` 没有符号/重定位信息，`ldr r0,[pc,#imm]` 指向的常量被当代码或
   未定义数据，于是出现 `DAT_xxxxxxxx` 满天飞、`UNRECOVERED_JUMPTABLE`。这是输入决定的，不是工具链问题。
   要做"漂亮"的反编译，得先给 Ghidra 一张"代码区间/数据区间"表（上游 `src/` 里其实有线索）。
2. **函数边界在数据密集区会错**。典型是 `0x20088` 那种"size 很小、C 很长"的伪影（§4⑤）。
3. **`externals` 无意义**（§6.2 建议 4）。
4. **字符串引用覆盖低**（2.1–2.6%）。Ghidra 只认它认出来的 string；`kit/mapgen.py` 自己扫的字符串是更好的 oracle。
5. **12.1.4 ≠ 任务书的 11.x**。能力无缺口，但报告里的行号/函数名如果跟别人的 11.x 对不上，原因在这。
6. **`_proj/` 已删**（823 MB 的 Ghidra 工程）。要 GUI 复核就重跑 `import.sh`（约 9 分钟重建工程）。
7. **任务书的 GX9 基址 `0x04000000` 与项目实测 `0x03E80000` 冲突**，本报告按"两个都给 + 用证据推荐"处理，
   没有替谁改数。

---

## 8. 复现清单（照抄能跑）

| 步骤 | 命令 | 预期 |
|---|---|---|
| 环境 | `. tools/ghidra/env.sh` | `java -version` 出 21.0.13.1 |
| 自检 | `tools/ghidra/ghidra_12.1.4_PUBLIC/support/analyzeHeadless` | 打印用法，不报 java missing |
| 导出 GX80 | `tools/ghidra/import.sh gx80 out/gx80_dec/03_program.bin 0x20000 0x20000 0x20088 T:0x20090` | `SUMMARY … functions=21216 decompiled=21212` |
| 导出 GX9 | `tools/ghidra/import.sh gx9_b3e8 out/gx9_dec/03_program.bin 0x03E80000 0x03E80000 0x03E8008c T:0x03E80094` | `functions=21971 decompiled=21968` |
| 配对 | `python tools/ghidra/xmatch.py out/ghidra/gx80 out/ghidra/gx9_b3e8 -o out/ghidra/xmatch_gx80_gx9.tsv` | `exact-unique=5937` |

输入哈希（复现时先对一下）：

| 镜像 | sha256 |
|---|---|
| `out/gx80_dec/03_program.bin` | `97958de3d71384d7234ee1c449bfda902052d730059026e7210d14fdf729472d` |
| `out/gx9_dec/03_program.bin` | `72f1c9063ed462c6105f1f7ddfadef582d7c832a6aa394ce1e87a1790b03c65c` |

---

## 9. 对台账的影响（不新增 id，交由 lead 决定）

已知开放项 **`T05`（GX9 地址映射：261 个 program_code 地址的等价函数定位，状态 open）**
本报告给了它三样可直接用的输入：① 两镜像全量函数边界与调用图；② 5,937 对唯一配对表；
③ 基址已用 8 个锚点交叉验证（`0x03E80000`）。

以下三条**是建议、不是已登记的待办**，要不要进 `_todo.json` 由 lead 定：

1. 把 261 个地址按 `entry / inner(delta) / data / unknown` 分类（§6.2 建议 1）；
2. 用 `externals`/MMIO 表补外部依赖信号（§6.2 建议 4）；
3. 修 7 个反编译失败函数（§3，提高 timeout 重试即可）。

本报告与 `tools/ghidra/`、`out/ghidra/` 之外的文件没有任何写入。
