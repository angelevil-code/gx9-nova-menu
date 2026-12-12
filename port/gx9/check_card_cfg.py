#!/usr/bin/env python3
"""check_card_cfg.py -- 校验卡上的 NOVAHOLD.CFG 是否会被 payload 接受。

范围表按 navv4 的 cfg_num() 参数填（同时覆盖 navv2/navv3 的全部键）；
PAGE 0..5 / SEL 0..15 是 navv4 的 6 页模型，v3 只有 4 页（PAGE 只能 0..3）。

为什么需要：payload 的 `cfg_num()` 对**超出取值范围**的值是**静默忽略**的（该行不算 key，
cfg 回落到默认值）。2026-12-08 真机就踩了这个坑：写 `HOLD=180000`（上限 60000）→
被静默丢弃 → 回落默认 15000 ms → 用户按到第 4 步时被 15 秒超时踢出，还以为是按键问题。

用法:
    python port/gx9/navv3/check_card_cfg.py "C:\\Users\\...\\NOVAHOLD.CFG"
"""
import re
import sys

# 与 navv3/navanav.c 的 cfg_num() 调用一一对应：(最小值, 最大值)
RANGES = {
    # navv2/navv3 键
    "HOOK": (0, 1), "FRAMES": (1, 6000), "HOLD": (0, 60000), "SETTLE": (0, 60000),
    "WAIT": (0, 60000), "PROBE": (0, 1), "DRAW": (0, 1), "INTACT": (0, 1),
    "REPAIR": (0, 1), "RERENDER": (0, 1), "PAGE": (0, 12), "SEL": (0, 31),
    "KEYADDR": (0, 0xFFFFFFFF), "KEY_UP": (0, 0xFFFFFFFF), "KEY_DOWN": (0, 0xFFFFFFFF),
    "KEY_SET": (0, 0xFFFFFFFF), "KEY_BACK": (0, 0xFFFFFFFF), "KEY_AFAE": (0, 0xFFFFFFFF),
    "KEY_PREV": (0, 0xFFFFFFFF), "KEY_NEXT": (0, 0xFFFFFFFF),
    # navv4 新增
    "OSDOFF": (0, 1), "MUTEKEY": (0, 2),
    # navprobe 新增
    "DUMPMENU": (0, 1), "INJECT": (0, 1), "MYMENU": (0, 1), "WATCH": (0, 20000),
    "REVERT": (0, 1),
    "SAMPLE_MS": (100, 60000), "SAMPLES": (1, 16),
    "SCANLO": (0x04000000, 0x0FFFFFFF), "SCANHI": (0x04000000, 0x0FFFFFFF), "PANELW": (0, 2048), "PATTERN": (0, 1), "INV": (0, 1),
    # navset 新增（port/gx9/navset/navset.c 的 cfg_num() 一一对应）
    "L2SET": (0, 1),
    # navv10 新增（port/gx9/navv10/navanav.c 的 cfg_num() 一一对应）：
    #   REAL=0/1  默认 1；0 = 行为与 navv9 逐字节等价（回退开关）
    #   P0L1=0/1/2 默认 1；SET 落在不能写的行时：0 只说一句 / 1 开固件原生界面并交还屏幕 / 2 开了但继续冻结
    "REAL": (0, 1), "P0L1": (0, 2),
    # navv11 新增（port/gx9/navv11/navanav.c 的 cfg_num() 一一对应）：
    #   P9REAL=0/1 默认 1；0 = 相机页 9 留在菜单里但全只读（0 次字段读/写/调用）
    #   P9L1=0/1/2 默认 1；页 9 不能写的行：0 只说一句 / 1 开原生界面并交还屏幕 / 2 开了但继续冻结
    #   P23L1=0/1 默认 1；相机页 2/3 只预览：1 = 按 SET 开原生界面，0 = 只提示不发调用
    "P9REAL": (0, 1), "P9L1": (0, 2), "P23L1": (0, 1),
    # navv12 新增（port/gx9/navv12/navanav.c 的 cfg_num() 一一对应）：
    #   UIHOOK=0/1 默认 0；1 = 把相机 UI 任务的 msg_recv 站点接到 relay/nv_ui_recv
    #   UIQ=0/1    默认 0；1 = 页 0/页 9 的 level-2 commit 排进 UI 任务（需 UIHOOK 装钩成功）
    #   UITEST=0/1 默认 0；1 = 排一个 no-op job 并等 300 ms（日志 uitest=/uiself=）
    "UIHOOK": (0, 1), "UIQ": (0, 1), "UITEST": (0, 1),
    # navv13 新增（port/gx9/navv13/navanav.c 的 cfg_num() 一一对应）：
    #   LUTPROBE=0/1 默认 0；1 = 只读探针，把四个已知 3D-LUT 槽的 unit/flags/value/mode/签名打进日志
    #   LUTHOOK=0/1  默认 0；1 = 装 0x0403F31E 的单点 BL（写 section 后调固件自己的 apply）
    "LUTPROBE": (0, 1), "LUTHOOK": (0, 1),
    # navv14 新增（port/gx9/navv14/navanav.c 的 cfg_num() 一一对应）：
    #   L1A2STEP=0/1 默认 0；1 = 0x1A ISO 上限两步配方（先单字节 poke 0x0613B717=0x2B 再提交）
    "L1A2STEP": (0, 1),    "WHITELIST_STRICT": (0, 1),
    # navv15 新增（port/gx9/navv15/navanav.c 的 cfg_num() 一一对应；三者默认都是 1）：
    #   FUSE=0/1   默认 1；1 = 卡上 A:\GX9BOOT.RUN 崩溃熔断生效（fail_count>=3 一个钩子都不装）
    #   SAFE=0/1   默认 1；1 = 卡上存在 A:\GX9SAFE.TXT 就零钩子启动（stage=4）
    #   IDGATE=0/1 默认 1；1 = 装钩前校验固件版本字/机型串/站点原值，任一不符不装
    "FUSE": (0, 1), "SAFE": (0, 1), "IDGATE": (0, 1),
    # navv24 新增（port/gx9/navv24/navanav.c 的 cfg_num() 一一对应）：
    #   RAMFUSE=0/1 默认 0；1 = 崩溃熔断计数放在 RAM（loader_status.user[0]/[1]），零文件 IO；
    #                  0 = 与 navv19 逐字节等价（那两个 user 字不读也不写）
    "RAMFUSE": (0, 1),
    "EXITWATCH": (0, 1), "UNINSTALL": (0, 1),
    "SUBMIT_GUARD": (0, 1), "GUARD_WIN": (0, 1), "GUARD_MEASURE": (0, 1),
    # navsub 新增（port/gx9/navsub/navsub.c 的 cfg_num() 一一对应）
    #   SUB0=0/1   默认 0；1 = 合成 sub 值表实验（会写相机 RAM）
    #   SUBVAL=0/1 默认 0；0 = 表值 0（净变化 0），1 = 表值 3（eep+0x88 bit9 客观回读）
    "SUB0": (0, 1), "SUBVAL": (0, 1),
    # nandbak 新增（port/gx9/nandbak/nandbak.c 的 cfg_num() 一一对应）
    "NANDBAK": (0, 1), "FULL": (0, 1),
    "OFFSET": (0x40000000, 0x470BFFFF), "LEN": (1, 0x01000000),
}
DEFAULTS = {"FRAMES": 300, "HOLD": 15000, "OSDOFF": 0, "SETTLE": 3000, "PROBE": 1, "DRAW": 1, "INTACT": 1, "L2SET": 0}
MAX_SIZE = 1023        # navv41: the payload reads 2047 B; a CARD is capped at 1023 so a clipped read is impossible by construction


def is_probe_mode(seen):
    """探测型载荷不交互，键位映射可选（navprobe 用 PROBE/DUMPMENU 标识，nandbak 用 NANDBAK）。"""
    return "PROBE" in seen or "DUMPMENU" in seen or "NANDBAK" in seen


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = sys.argv[1]
    raw = open(path, "rb").read()
    print(f"  {path}\n  {len(raw)} B（上限 {MAX_SIZE}）")
    bad = 0
    if len(raw) > MAX_SIZE:
        print(f"  ✗ 超过 {MAX_SIZE} B：载荷的读缓冲是 2048 B，超过 1023 B 的卡按策略不接受"
              "（超额时 navv41 会拒绝安装并打 cfgtrunc=1/cfglen=，不再静默截断）"); bad += 1
    seen = set()
    for line in raw.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([A-Z_][A-Z0-9_]*)=(0x[0-9A-Fa-f]+|\d+)$", line)
        if not m:
            print(f"  ? 无法解析：{line!r}"); bad += 1; continue
        k, v = m.group(1), int(m.group(2), 0)
        if k not in RANGES:
            print(f"  ? 未知键 {k}（payload 会忽略它）"); bad += 1; continue
        lo, hi = RANGES[k]
        if not (lo <= v <= hi):
            print(f"  ✗ {k}={v} 超出 [{lo},{hi}] → **会被静默忽略**，回落到默认 "
                  f"{DEFAULTS.get(k, '内部默认')}"); bad += 1
        else:
            print(f"  ✓ {k}={v}")
        seen.add(k)
    if is_probe_mode(seen):
        print("  · 探测型载荷（PROBE/DUMPMENU）：不要求键位映射")
    else:
        for k in ("KEY_UP", "KEY_DOWN", "KEY_SET", "KEY_BACK"):
            if k not in seen:
                print(f"  ! 缺少 {k}（改值/退出会不可用）"); bad += 1
    print()
    print("PASS -- 每个值都在 payload 接受的范围内" if bad == 0 else f"FAIL -- {bad} 处问题")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
