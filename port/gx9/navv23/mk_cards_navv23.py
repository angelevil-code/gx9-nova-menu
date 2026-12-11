#!/usr/bin/env python3
"""mk_cards_navv23.py -- build the TWO navv23 desktop cards.

  GX9卡-navv23-护栏写   REAL=1 SUBMIT_GUARD=1          the guard around every level-2 commit
  GX9卡-navv23-测量     REAL=1 SUBMIT_GUARD=1 GUARD_MEASURE=1
                                                        the per-row measurement (a:\\NAVGUARD.LOG)

BOTH cards are navv19's write configuration (OSDOFF=1, MUTEKEY=0, UIHOOK=0, UIQ=0, LUTHOOK=0,
WHITELIST_STRICT=0, SAFE=1, IDGATE=1) with two deliberate differences:

  * SUBMIT_GUARD=1 (the whole point), and
  * P9REAL=1.  navv19's card closed camera page 9 (P9REAL=0) because a page-9 commit could side-write
    with no detection.  That is exactly what the guard now detects and rolls back, and the
    measurement card must be able to try page 9's rows at all -- so both cards open page 9.

Every card is validated with port/gx9/check_card_cfg.py (exit 0, all six key masks present), the
BIN with kit/payload_seal.py verify, and the CFG is booted in unicorn:
  * 护栏写: verdict=HOOKED, wl=13, guard=1 win=1, a whitelisted commit is `guard=ok side=0`, and
    the guard's census line is in NOVAHOLD.LOG;
  * 测量: the same, plus the round runs at the 2nd suppressed exchange and a:\\NAVGUARD.LOG has the
    41 row lines + the round line with residual=0.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV23.BIN"
PACK = OUT / "NOVALANG_NAVV23.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv23 = navv19 + SUBMIT_GUARD (the txt file explains every key)
HOOK=1
DRAW=1
PROBE=0
FRAMES=6000
HOLD=0
SETTLE=3000
OSDOFF={osdoff}
MUTEKEY={mutekey}
REAL={real}
P9REAL={p9real}
P9L1={p9l1}
P23L1={p23l1}
P0L1=1
KEYADDR=0x062191A8
KEY_UP=0x08
KEY_PREV=0x40
KEY_DOWN=0x10
KEY_NEXT=0x20
KEY_SET=0x1000
KEY_BACK=0x480
UIHOOK={uihook}
UIQ={uiq}
UITEST=0
LUTHOOK={luthook}
LUTPROBE=0
L1A2STEP=0
WHITELIST_STRICT={strict}
SUBMIT_GUARD={guard}
GUARD_WIN=1
GUARD_MEASURE={measure}
FUSE=0
SAFE=1
IDGATE=1
"""

SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARD_TAIL = """════ navv23：提交护栏（SUBMIT_GUARD） ════
  本卡：{which}　　CFG：{osd_line}

【这次改了什么（只有一处，其余与 navv19 相同）】
  给每一次“页 0 / 页 9 的二级提交”包一层护栏：
    1 提交前先快照 live RAM 三块：
        窗口 0x06137C90..+0x4740（页 0/9 的全部字段都在里面，并包含 0x0613B518 的 664 B 镜像块）
        eep 0x03EAF000..+0x664
        计数器 0x03E9F100..+0x20（我们自己的 loader_status，只登记、绝不回滚）
    2 正常提交（G_BLOCK + p_call 0x04270043）
    3 读回，逐字节 diff
    4 判定：diff 必须落在本行声明的 mask 内（字段地址 + 位域，mask 由 page0_fields.h 的字段表
      生成，不是手写）。超范围时：
        4a 用快照把超范围字节写回（best effort）
        4b 再快照一次，确认写回是否真的落地（日志 rb=ok|fail，绝不假设成功）
        4c 本行自己的字段也用原值提交回去，日志 ok=0 why=guard，提示行显示 "Rolled back"
           （写回失败则显示 "Rollback failed"）
    5 日志：guard=ok|rollback|cap、side=<超范围字节数>、以及最多 8 条 地址:旧:新

【什么时候你会看到它】
  guard=ok       diff 只在字段内（正常写），side=0，不回滚
  guard=rollback 改了本行字段以外的东西 → 已自动写回；行值回到原值，提示 "Rolled back"
  guard=cap     单次改动超过 64 字节（mask 写错/固件异常）→ 判失败并回滚
  rb=fail       写回没有落地 —— 这是真话，不是成功；提示 "Rollback failed"
  计数器区（loader_status）被改了只会记 ctr=，永远不回滚（把我们自己的崩溃计数改回去等于毁证据）

【本卡与 navv19 的两点不同（其余完全一样）】
  · SUBMIT_GUARD=1；GUARD_WIN=1（=0 就只审计两块 664 B，实测会漏掉 0x000A 的 3 个侧写字节，
    所以默认 1）。
  · P9REAL=1。navv19 的写卡把页 9 关掉是因为页 9 提交可能侧写且无法发现；现在护栏能发现并
    回滚，测量卡也必须在页 9 上跑。如果你只想要页 0，把 P9REAL 改 0 即可（护栏对页 0 仍然生效）。

【测量卡（GX9卡-navv23-测量）额外做什么】
  第 2 帧自动跑一轮：页 0 的 26 条未开放行 + 页 9 的 15 条未开放行，每条用“该行值表里第一个
  与当前值不同的合法值”提交一次（护栏包着），然后用原值提交一次恢复，结果一行一条写到
  a:\\NAVGUARD.LOG；整轮结束后再做一次全量快照比对，写 round=ok|residual=N。
  · 这**真的会改相机设置**：只在实验台/备用卡上用。页 0 的 26 条里有 10 条没有值表（无字段或
    被门禁拒绝），日志记 mask=skip，不会提交。
  · 页 9 的 15 条里 9 条可提交、6 条 skip。
  · 整轮结束后每条都恢复原值；若 round=residual 非 0，说明有字节没能恢复（日志里有地址），
    请把这一行发回来 —— 这正是我们要测量的东西。

【日志怎么看（三个文件）】
  NOVAHOLD.LOG   汇总。带护栏时多一行：
                 guard=1 win=1 sgn=<护栏提交数> sgok= sgrb= sgcap= sgside= sgctr= sgmax=64 gm=<测量跑过没>
  NAVW10/NAVW11.LOG  每次提交一行 p0wr/p9wr，护栏字段在最前面：
                 ... ok=0 why=guard guard=rollback side=3 rb=ok
                 下一行 p0gd/p9gd 是超范围字节清单（≤8 条）：061381FA:88:00;...
  NAVGUARD.LOG   只有测量卡会写：一行一条，末尾 round=... residual=...

【安全边界（明说）】
  · 真机未跑：以上全部是离线证据（真固件字节 + unicorn + 真 dispatcher）。真机请先跑测量卡，
    把 a:\\NAVGUARD.LOG 发回来。
  · 护栏只能看见它快照的三块 RAM。相机自己的 EEPROM 落盘时刻、以及这三块以外的 RAM，
    本版不审计（报告里写了为什么：0x000A 的侧写在 0x061381FA，正好落在窗口内；窗口外的
    尚未测量）。
  · 回滚是“把快照字节写回 RAM”，不是“撤销固件已经做的 EEPROM 写”。best effort；成功与否
    以 rb= 为准。
  · 不受护栏影响的路径：REAL=0 / 白名单拒绝 / 卡上 GUARD_MEASURE=0 时都不跑护栏的测量；
    SUBMIT_GUARD=0 时整条护栏代码不执行（与 navv19 逐字节等价，见 test_navv23_equiv.py）。

[exit code: 0]
"""

CARDS = [
    dict(name="GX9卡-navv23-护栏写", which="护栏写（页 0+页 9，每次提交都过护栏）",
         real=1, p9real=1, p9l1=1, p23l1=1, osdoff=1, mutekey=0, uihook=0, uiq=0, luthook=0,
         strict=0, guard=1, measure=0,
         osd_line="REAL=1 P9REAL=1 SUBMIT_GUARD=1 GUARD_WIN=1 GUARD_MEASURE=0 "
                  "WHITELIST_STRICT=0 SAFE=1 IDGATE=1", nfiles=4),
    dict(name="GX9卡-navv23-测量", which="测量（跑 26+15 条未开放行，写 NAVGUARD.LOG）",
         real=1, p9real=1, p9l1=1, p23l1=1, osdoff=1, mutekey=0, uihook=0, uiq=0, luthook=0,
         strict=0, guard=1, measure=1,
         osd_line="REAL=1 P9REAL=1 SUBMIT_GUARD=1 GUARD_WIN=1 GUARD_MEASURE=1 "
                  "WHITELIST_STRICT=0 SAFE=1 IDGATE=1", nfiles=4),
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_syms() -> dict:
    out = {}
    for line in (HERE / "out" / "navanav.nm.txt").read_text(encoding="utf-8",
                                                            errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "TtBbDd":
            out[parts[2]] = int(parts[0], 16)
    return out


def call2(m, addr, a, b):
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR
    uc = m.uc
    uc.reg_write(UC_ARM_REG_R0, a & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_R1, b & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, 0x06FFFFF1)
    uc.emu_start(addr | 1, 0x06FFFFF0, count=20_000_000)
    return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0] & 0xFFFFFFFF


def verify_cards(blob: bytes, cases) -> int:
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(HERE.parent / "navv19"))
    import navv23_harness as N                        # noqa: E402  (plants the guard's RAM)
    import navv12_harness as P                        # noqa: E402
    import test_novanav_keys as T                     # noqa: E402
    syms = load_syms()
    bad = 0
    for name, cfg, measure in cases:
        try:
            m = N.GuardMachine(blob, cfg, plant_guard_ram=True)
            m.entry()
            if m.error:
                raise SystemExit("entry faulted: %s" % m.error)
            log = m.logtext()
            f = N.log_fields(log)
            checks = [
                ("verdict HOOKED, refuse=-",
                 N.logtok(log, "verdict") == "HOOKED" and N.logtok(log, "refuse") == "-"),
                ("wl=13 wl0=6 wl9=7 strict=0",
                 (f.get("wl"), f.get("wl0"), f.get("wl9"), f.get("strict"))
                 == ("13", "6", "7", "0")),
                ("guard=1 win=1 sgmax=64 in the summary",
                 N.logtok(log, "guard") == "1" and N.logtok(log, "win") == "1"
                 and N.logtok(log, "sgmax") == "64"),
                ("gm=0 before the round", N.logtok(log, "gm") == "0" or measure == 0),
            ]
            m.disp.clear()
            rc = call2(m, syms["p0_commit"], 6, P.FIELDS[6]["sub"].index(0x0001))
            ev = m.files.get(b"a:\\NAVW10.LOG", b"")
            checks.append(("a whitelisted commit reaches the dispatcher (rc=1)", rc == 1))
            checks.append(("the commit is guard=ok side=0",
                           b"guard=ok" in ev and b"side=0" in ev and b"ok=1" in ev))
            if measure:
                for _ in range(2):
                    m.wrapper()
                t = m.files.get(b"a:\\NAVGUARD.LOG", b"").decode("latin-1", "replace")
                checks.append(("the measurement round ran", "round=" in t))
                checks.append(("41 row lines + the round line",
                               t.count("p0 ") == 26 and t.count("p9 ") == 15))
                checks.append(("the round left no residual", "round=ok residual=0" in t))
            else:
                checks.append(("a:\\NAVGUARD.LOG is not written by the write card",
                               m.files.get(b"a:\\NAVGUARD.LOG") is None))
            for what, good in checks:
                print(f"  verify {name}: {'PASS' if good else 'FAIL'}  ({what})")
            if not all(g for _, g in checks):
                print("   log:", log[:300].replace("\n", " | "))
                bad += 1
        except (SystemExit, Exception) as exc:            # noqa: BLE001
            print(f"  verify {name}: FAIL  ({type(exc).__name__}: {exc})")
            bad += 1
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit(f"missing {BIN} -- run build_navv23.sh first")
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    size = int.from_bytes(blob[4:8], "little")
    if len(blob) != size + TRAILER or blob[size:size + 4] != b"GX9S":
        raise SystemExit(f"not the sealed artefact: {len(blob)} B, size word {size}, "
                         f"trailer {blob[size:size + 4]!r}")
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(BIN)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("kit/payload_seal.py verify failed on the card BIN")
    pack = PACK.read_bytes()
    if len(pack) != PACK_LEN or sha(PACK) != PACK_SHA:
        raise SystemExit(f"the language pack is {len(pack)} B {sha(PACK)} -- want {PACK_LEN} B "
                         f"{PACK_SHA}")
    print(f"artefact {BIN.name}: {len(blob):,} B (raw {size:,} + {TRAILER}) sha256={sha(BIN)}")
    print(f"pack     {PACK.name}: {len(pack):,} B sha256={sha(PACK)}\n")

    bad = 0
    cases = []
    for spec in CARDS:
        d = desk / spec["name"]
        cfg = CFG.format(**spec).encode("utf-8")
        txt = CARD_TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                               cfg_len=len(cfg), pack_len=len(pack), **spec).encode("utf-8")
        if len(cfg) > 512:
            print(f"  x the CFG is {len(cfg)} B (the payload truncates over 512)")
            bad += 1
            continue
        missing = [k for k in SIX_KEYS if k.encode() not in cfg]
        print(f"  six key masks: {'PASS' if not missing else 'FAIL'}  "
              f"({', '.join(SIX_KEYS)})")
        if missing:
            bad += 1
        if d.exists() and not a.force:
            print(f"  ! {d} already exists -- left alone (use --force to replace)")
            continue
        d.mkdir(parents=True, exist_ok=True)
        (d / "GX9LDR.BIN").write_bytes(blob)
        (d / "NOVAHOLD.CFG").write_bytes(cfg)
        (d / "NOVALANG.BIN").write_bytes(pack)
        (d / "怎么用.txt").write_bytes(txt)
        print(f"=== {spec['name']}")
        print(f"  GX9LDR.BIN   {len(blob):,} B  sha256={sha(d / 'GX9LDR.BIN')}")
        print(f"  NOVAHOLD.CFG {len(cfg)} B  {spec['osd_line']}")
        print(f"  NOVALANG.BIN {len(pack):,} B  sha256={sha(d / 'NOVALANG.BIN')}")
        print(f"  怎么用.txt    {len(txt):,} B")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-B", str(HERE / "check_cfg_navv23.py"),
                            str(d / "NOVAHOLD.CFG")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env)
        out = r.stdout.splitlines()
        print(f"  check_cfg_navv23: {'PASS' if r.returncode == 0 else 'FAIL'}  "
              f"{[ln for ln in out if ln.strip()][-1] if out else ''}")
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV23.BIN")
            bad += 1
        cases.append((spec["name"], cfg, spec["measure"]))

    print("\nverifying the cards in unicorn")
    bad += verify_cards(blob, cases)
    print()
    if bad:
        print("CARD FAIL")
        return 1
    print("CARD PASS -- %d cards (guard=%s)" % (len(CARDS),
                                                ", ".join(str(c["guard"]) for c in CARDS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
