#!/usr/bin/env python3
"""mk_cards_navv25.py -- build the TWO navv25 desktop cards.

  GX9卡-navv25-PS探针   REAL=1 SUBMIT_GUARD=1 PSTYLE_PROBE=1 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0
                        the probe: two identical level-2 submits of 0x001F at the 2nd suppressed
                        exchange, a:\\NAVPS.LOG, "PS probe: ok" / "PS probe: no effect"
  GX9卡-navv25-对照     the SAME flight with PSTYLE_PROBE=0 (navv23's behaviour, byte for byte)

BOTH cards are navv23's write configuration (OSDOFF=1, MUTEKEY=0, UIHOOK=0, UIQ=0, LUTHOOK=0,
WHITELIST_STRICT=0, SAFE=1, IDGATE=1, P9REAL=1) with the PSTYLE keys added.  The control card
spells all three PSTYLE keys at their OFF/default values so the operator can see that the keys
themselves change nothing.

Every card is validated with check_cfg_navv25.py (exit 0, all six key masks present), the BIN with
kit/payload_seal.py verify, and the CFG is booted in unicorn with the REAL firmware dispatcher:
  * PS探针: verdict=HOOKED, ps_probe_done=1, ps_ok=1, a:\\NAVPS.LOG has `pstyle=ok`, and the
    hint row shows "PS probe: ok";
  * 对照:   verdict=HOOKED, ps_probe_done=0, no a:\\NAVPS.LOG, no psprobe= field.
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
BIN = OUT / "GX9LDR_NAVV25.BIN"
PACK = OUT / "NOVALANG_NAVV25.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv25 = navv23 + PSTYLE_PROBE (the txt file explains every key)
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
PSTYLE_PROBE={psprobe}
PSTYLE_ITEM={psitem}
PSTYLE_VALUE={psvalue}
FUSE=0
SAFE=1
IDGATE=1
"""

SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARD_TAIL = """════ navv25：Photo Style 探针（PSTYLE_PROBE）+ 第 4 审计区 ════
  本卡：{which}　　CFG：{osd_line}

【navv25 只在 navv23 上多了两件事】
  1 PSTYLE_PROBE=1 时，在第 2 个被抑制的 exchange 上，用与菜单提交完全相同的路径
    （G_BLOCK{{page=0,item=PSTYLE_ITEM,value=PSTYLE_VALUE,level=2,table=0x05EB08E0}}
      → p_call(0x04270043)）把同一个空提交做两遍：
      第 1 遍：固件跑 case 0x0426E814 → 0x0413E53A（重算 Photo Style/派生菜单表）
                → 0x041AFE5E（把 0x061293F8 写成 1）
      第 2 遍：同一样本再跑一次，派生菜单表必须一个字节都不再动（幂等）
    两遍都包在提交护栏里，但用“空 mask”：三个设置区（WIN/EEP/CTR 及 664 B 镜像）
    任何一个字节动了都会被写回，并判探针失败。
  2 第 4 审计区：0x05EB0000..0x05EB9800（派生菜单/描述符表）。navv23 的护栏看不见它；
    navv25 只有在 PSTYLE_PROBE=1 时才快照它，判据是“首次 ≤0x100 B、第二次 0 B”，
    不是“零变化”。PSTYLE_PROBE=0 时这一区根本不启用（与 navv23 逐字节等价）。

【什么时候你会看到它】
  屏幕：探针成功后提示行显示 "PS probe: ok"；失败显示 "PS probe: no effect"。
        探头期间画面应有短暂停顿（两次同步提交，真机预计几十 ms），不应黑屏/重启/菜单错乱。
  日志 a:\\NAVPS.LOG（只有 PSTYLE_PROBE=1 才会写）：
        navv25 PSTYLE probe: item=001F value=0000 (two identical guarded submits)
        ps1 case=1 apply=1 flag=0->1 rej=0000 win=0 eep=0 ctr=0 x664=0 reg=127
        ps2 case=1 apply=1 flag=1->1 rej=0000 win=0 eep=0 ctr=0 x664=0 reg=0
        pscrit psflag=0->1 && psrej=0000 && win=0 && eep=0 && ctr=0 && x664=0 && second=0
        pstyle=ok
        psprobe=1 pst=1 item=001F value=0000 pscase=2 psapply=2 psflag=0->1 psrej=0000
                 psreg1=127 psreg2=0 win=0 eep=0 ctr=0 x664=0 second=0 psok=1 pstyle=ok
  汇总 NOVAHOLD.LOG：带护栏时多一行 guard=…；本卡还多一行 psprobe=…（只在本卡出现）。

【上机怎么判成功 / 失败（一句话）】
  成功 = a:\\NAVPS.LOG 最后一行是 pstyle=ok，且其中
         psflag=0->1、psrej=0000、win=eep=ctr=x664=0、psreg2=0（second=0）、psok=1，
         屏幕提示 "PS probe: ok"。
  失败 = 日志写着 "PS probe: no effect" / pstyle=no effect / psok=0；或 psreg2≠0（不幂等）；
         或 win/eep/ctr/x664 非 0（设置区被动了）；或屏幕黑屏/重启/按键无响应
         —— 立即关机、拔电池 ≥2 分钟，换回对照卡，把 a:\\NAVPS.LOG 发回来。

【本卡数值（只读证据，不是设置写入承诺）】
  pscase/psapply 由 G_BLOCK+0x14 的“作业完成”握手字节计数（0x04265868 在 case 跑完时置 1；
  门禁拒绝路径不会到那里）。psapply 必然等于 pscase：到 +0x14 的唯一路径经过
  bl 0x0413E53A；sl==0 的分支（0x0426E8B0）直接跳去 pop，永远不会置 +0x14。
  psflag 是 0x041AFE5E 写的回执（case 体第二个 bl），0->1 是“case 体完整跑完”的第二证人。
  psreg1 预期 127（首次把派生表从当前状态重算到“设置对应状态”），psreg2 必须 0。
  真机可能首次就是 0（若相机此前已经处于同一状态），首调 0 也算通过；second 必须 0。

【安全边界（明说）】
  · 本卡不写 0x061293F8，也不写 0x061387B4（拒绝记账）；探针只读它们。唯一新增的写是
    G_BLOCK（每次提交本来就要写的作业块）里的握手字节 +0x14（提交前清 0、提交后读回、
    随后恢复 G_BLOCK 原字节）。
  · 没有代码补丁、没有 trampoline：探针不调用 0x84003AB3（第二参数是输出块指针，传 0 会写
    地址 0 —— 已知崩点），走的就是已验证的 G_BLOCK + p_call(0x04270043)。
  · 未证：真机未跑。0x001F 的两次提交在真机上的耗时、以及首次 127 B 派生重算的实际屏幕
    表现（可能有一次性菜单重绘）都还没实测。
  · 探针跑完建议重启一次再做别的提交（派生表里少数行状态可能处于中间态；重启是最便宜的回滚）。

[exit code: 0]
"""

CARDS = [
    dict(name="GX9卡-navv25-PS探针", which="PS 探针（PSTYLE_PROBE=1，提交 0x001F 两遍）",
         real=1, p9real=1, p9l1=1, p23l1=1, osdoff=1, mutekey=0, uihook=0, uiq=0, luthook=0,
         strict=0, guard=1, measure=0, psprobe=1, psitem="0x001F", psvalue="0x0000",
         osd_line="REAL=1 SUBMIT_GUARD=1 PSTYLE_PROBE=1 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 "
                  "WHITELIST_STRICT=0 SAFE=1 IDGATE=1", probe=True),
    dict(name="GX9卡-navv25-对照", which="对照（PSTYLE_PROBE=0，与 navv23 行为等价）",
         real=1, p9real=1, p9l1=1, p23l1=1, osdoff=1, mutekey=0, uihook=0, uiq=0, luthook=0,
         strict=0, guard=1, measure=0, psprobe=0, psitem="0x001F", psvalue="0x0000",
         osd_line="REAL=1 SUBMIT_GUARD=1 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0 "
                  "WHITELIST_STRICT=0 SAFE=1 IDGATE=1", probe=False),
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
    sys.path.insert(0, str(HERE.parent / "navv23"))
    import navv23_harness as N                        # noqa: E402
    syms = load_syms()
    bad = 0
    for name, cfg, probe in cases:
        try:
            m = N.GuardMachine(blob, cfg, real_dispatch=True, plant_guard_ram=True)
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
            ]
            m.disp.clear()
            for _ in range(3):
                m.wrapper()
            if probe:
                t = m.files.get(b"a:\\NAVPS.LOG", b"").decode("latin-1", "replace")
                checks += [
                    ("ps_probe_done()==1", call2(m, syms["ps_probe_done"], 0, 0) == 1),
                    ("ps_ok()==1", call2(m, syms["ps_ok"], 0, 0) == 1),
                    ("a:\\NAVPS.LOG says pstyle=ok", "pstyle=ok" in t),
                    ("NAVPS carries psreg1=127", "psreg1=127" in t),
                    ("NAVPS carries psreg2=0 and second=0",
                     "psreg2=0" in t and "second=0" in t),
                    ("the hint row says 'PS probe: ok'",
                     N.H.cstr(m.uc, call2(m, syms["ui_toast_get"], 0, 0)) == b"PS probe: ok"),
                ]
            else:
                checks += [
                    ("ps_probe_done()==0", call2(m, syms["ps_probe_done"], 0, 0) == 0),
                    ("no a:\\NAVPS.LOG", b"a:\\NAVPS.LOG" not in m.files),
                    ("no psprobe= field in the summary", "psprobe=" not in log),
                ]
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
        raise SystemExit(f"missing {BIN} -- run build_navv25.sh first")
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
        r = subprocess.run([sys.executable, "-B", str(HERE / "check_cfg_navv25.py"),
                            str(d / "NOVAHOLD.CFG")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env)
        out = r.stdout.splitlines()
        print(f"  check_cfg_navv25: {'PASS' if r.returncode == 0 else 'FAIL'}  "
              f"{[ln for ln in out if ln.strip()][-1] if out else ''}")
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV25.BIN")
            bad += 1
        cases.append((spec["name"], cfg, spec["probe"]))

    print("\nverifying the cards in unicorn (REAL dispatcher)")
    bad += verify_cards(blob, cases)
    print()
    if bad:
        print("CARD FAIL")
        return 1
    print("CARD PASS -- %d cards (PSTYLE_PROBE=%s)" % (len(CARDS),
                                                       ", ".join(str(c["psprobe"]) for c in CARDS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
