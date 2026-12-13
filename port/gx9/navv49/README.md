# navv49 —— navv46 加一处：**异常重启自动熔断**（RAM 计数器，不写卡）

基线：**navv46 整目录复制**。navv46 及更早**一个字节都没改**。
报告：[`reports/fuse-2026-12-13.md`](../../../reports/fuse-2026-12-13.md)。
交付物：`out/GX9LDR_NAVV49.BIN`（= `out/navv49.sealed.bin`，285 536 B，sha256 `e5b5f19…`）。

## 为什么

2026-12-13 的真机事故：navv41/43/44/45 的载荷让相机**复位**，复位后卡还插着 ⇒ 下次开机又装 ⇒
又复位 ⇒ 无限循环，只能拔电池。我们的载荷没有关机钩子，所以"崩了"和"用户正常关机"从卡上
看起来一模一样 —— 按卡上的"正常结束标记"判断会给每次正常关机记一次失败。

## 判据（不是"数复位几次"）

> **这一趟走到不可返回点（`install()`，第一次写固件）却没有回来证明自己。**

- **claim**（entry，`install()` 前一条）：`fail++`、`state=CLAIMED`、dcache clean；
- **prove**（`hook_swap` 里 30 s 且 120 次交换，或一次完整 release）：`fail=0`、`state=PROVEN`；
- **gate**（entry 第一个动作）：`fail >= 3` ⇒ 熔断，**什么都不装**。

三次"装了没回来"→ 第四次开机熔断。任何一次活过窗口/正常退出都清零。

## 计数器在哪

`0x00B2F000` 的 32 B（magic / fail / total / state / seq / claim_ms / canary flags / crc32）。
**不在卡上**（这个 FAT 没有 fsync/rename，`fs_open(1)` 截断，navv15/16 两轮已证明会误锁），
**也不在 `0x03E9F100`**（navv24 的位置在 program 段内，每次开机可能被重装清零）。
选在 loader 的 1 MiB 读窗口 `[0x00A13000, 0x00B13000)` **之外**、payload 槽 `[0x009F0000, 0x00B33000)`
之内：见 `fusemap.py`（从**已构建产物**重算，不是从源码断言）。

## 熔断态做什么

`entry()` 第一个动作读记录；`fail>=3` 且没有恢复请求时：写一行 `a:\NOVAFUSE.TXT`（幂等，内容相同就不写）
然后 `return V_FUSE`。**零固件写入、零任务、零钩子、零 dly_tsk、零像素**（测试用整空间 store 审计为空证明）。
唯一碰卡的地方：读 `a:\NOVAFUSE.OK`（恢复令牌）、读/写一次 `a:\NOVAFUSE.TXT`。

## 怎么恢复

1. 电脑上在卡根目录新建 `NOVAFUSE.OK`（任意内容，用一次就被截断消费）；或
2. 开机时**按住 Fn2+SET**（entry 采一次键字，不等待）。

## 构建与闸门

```sh
cd port/gx9/navv49
sh build49.sh     # -> out/navv49.sealed.bin（+ elf/disasm/nm/size）
sh check49.sh     # 1708 条断言：1705 绿 + 3 条从 navv46 继承的既有红（check49.sh 点名）
python -B fusemap.py   # 记录地址的内存图证明
# check49 在启动时把 out/luts 的 96 个 NOVALUT.BIN 快照到 out/lutsnap 再跑 LUT 套件
# （out/luts 是另一个工作流的实时输出，闸门不能测会动的 fixture）
```

## 文件

| 文件 | 作用 |
|---|---|
| `fuse.h` / `fuse.c` | 熔断模块：记录编解码、gate、claim、prove、recover、notice、canary |
| `navanav.c` | 唯一被改的载荷源文件（7 处调用点 + 3 个日志字段） |
| `navanav.ld` | 新增两条链接期断言：`.bss` 不得进入 canary A / canary B 的区域 |
| `build49.sh` | 重编 `navanav.c` + `fuse.c`，其余 37 个 `.o` 与 navv46 逐字节相同（F1 断言） |
| `check49.sh` | 一条命令的闸门 |
| `test_navv49_fuse.py` | 270 条：放置、记录、gate、三板循环、熔断态审计、证明窗口、恢复、损坏、回滚、DRAM canary、边界、源审计 |
| `test_navv43_equiv.py` 等 | 从 navv46 **逐字节复制**的既有套件（md5 相同），证明 AWAY=0 仍是 navv46 的逐字节 |
| `fusemap.py` | 记录地址的内存图（报告 1.3 的数字由它生成） |
