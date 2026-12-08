#!/usr/bin/env python3
"""NOVA-GX9 项目自检驱动：跑所有能找到的检查，汇总 PASS/FAIL。

用法：
  python tests/run_checks.py          # 全跑
  python tests/run_checks.py -k upd   # 只跑名字含 upd 的

每个检查是一个可独立运行的脚本：成功退出码 0 = PASS。
不存在（被跳过的）检查会标 SKIP 并打印原因，不算失败。
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")

CHECKS = [
    ("kit.selftest", ["kit/gx9info.py", "selftest"], "容器+AES 自检（FIPS 向量 + GM5 真固件）"),
    ("upd.containers", ["tests/test_upd.py"], "三机型容器模型不变量"),
    ("aes5.vectors", ["tests/test_aes5.py"], "5-round AES-CBC 单元测试"),
    ("mapgen.gm1-gm5", ["tests/test_mapgen.py"], "跨镜像映射器在 GM1↔GM5 上的验证"),
    ("memplan.gx9", ["tests/test_memplan.py"], "GX9 选址不与任何固件段重叠"),
    ("gensdk.failclosed", ["tests/test_gensdk.py"], "SDK 生成：未解析符号必须 #error"),
    ("gx9.verify", ["port/gx9/verify.py", "--no-suite", "--gbk"], "GX9 验收台：8 项指标 PASS/WARN/FAIL"),
]


def main(argv):
    only = None
    if "-k" in argv:
        only = argv[argv.index("-k") + 1]
    results = []
    for name, cmd, desc in CHECKS:
        if only and only not in name:
            continue
        path = os.path.join(ROOT, cmd[0])
        if not os.path.exists(path):
            results.append((name, "SKIP", desc, "脚本不存在"))
            print(f"[SKIP] {name:20s} {desc} —— 脚本不存在")
            continue
        full = ([sys.executable, cmd[0]] if cmd[0].endswith(".py") else list(cmd)) + cmd[1:]
        p = subprocess.run(full, cwd=ROOT, env=ENV, capture_output=True,
                           encoding="utf-8", errors="replace")
        ok = p.returncode == 0
        tail = (p.stdout or "").strip().splitlines()[-3:]
        results.append((name, "PASS" if ok else "FAIL", desc, " | ".join(tail)))
        print(f"[{'PASS' if ok else 'FAIL'}] {name:20s} {desc}")
        for line in tail:
            print(f"         {line}")
        if not ok and p.stderr.strip():
            print("         stderr:", p.stderr.strip().splitlines()[-1])

    npass = sum(1 for r in results if r[1] == "PASS")
    nfail = sum(1 for r in results if r[1] == "FAIL")
    nskip = sum(1 for r in results if r[1] == "SKIP")
    print(f"\n== {npass} PASS / {nfail} FAIL / {nskip} SKIP ==")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
