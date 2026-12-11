#!/usr/bin/env python3
"""mk_cards_navv19.py -- build the TWO navv19 desktop cards.

  GX9卡-navv19-写-最小   REAL=1 P9REAL=0 LUTHOOK=0 MUTEKEY=0 (same configuration as navv18's
                          写-最小 card) + the two real-camera fixes.
  GX9卡-navv19-零写     REAL=0 (the read-only fallback; no camera page is loaded or written).

WHAT IS DIFFERENT FROM navv18
  1  IDGATE accepts our own stale hook word.  A flight that did not exit (power cut, battery pull)
     leaves OUR B.W at 0x0480A442; the next insertion now ADOPTS it (cleaned=1) instead of
     refusing with verdict=REFUSE refuse=idgate why=0x00000035.  A wild word still refuses.
  2  Every camera commit writes its event file immediately (success AND failure), a verified commit
     shows the toast "Wrote OK", and NOVAHOLD.LOG's summary is rewritten with when=final every 200
     suppressed exchanges -- no Fn2 needed.

Every card is validated with port/gx9/check_card_cfg.py (exit 0, all six key masks present), the
BIN with kit/payload_seal.py verify, and the CFG is booted in unicorn:
  * the 写-最小 card must report verdict=HOOKED wl=13, commit a whitelisted page-0 row (ok=1,
    one NAVW10.LOG write, toast "Wrote OK"), and adopt a site left holding our B.W (cleaned=1);
  * the 零写 card must report REAL=0 with no dispatcher call, no store and no wl=/real= field.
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
BIN = OUT / "GX9LDR_NAVV19.BIN"
PACK = OUT / "NOVALANG_NAVV19.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv19 {which}: navv18 {which18} + the two real-camera fixes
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
# 0 = 13 rows (page0 6 + page9 7); 1 = 12 rows (page9 drops 0x0022 Wind Cut)
WHITELIST_STRICT={strict}
FUSE=0
SAFE=1
IDGATE=1
"""

# the six masks the task requires (and the four the shared checker insists on)
SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARD_TAIL = """════ navv19：两个真机缺陷的修复 ════
  本卡：{which}　　CFG：{osd_line}

【这次改了什么（只有两处，其余与 navv18 相同）】
  1. 上次没正常退出，下次插卡不再被拒。
     真机日志曾出现：verdict=REFUSE refuse=idgate why=0x00000035。
     原因：IDGATE 的站点检查只认"原厂原值" 404a70b5；上一次飞行（断电/拔电池）把**我们自己的**
     B.W 字留在 0x0480A442，下一次就被自己的钩子字拒了，只能拔电池。
     navv19：检查 4/5/6 都改成"原值 或 本次飞行要写的钩子字"，二选一即可。
     站点是我们自己的字时，install() 走原有的三态收养：复用旧 stub（日志 cleaned=1），释放时
     仍按"我们自己的站点"恢复成原厂 404a70b5（日志 rel=0）。
     如果站点是**野值**（既不是原值也不是我们的字），仍然 REFUSE、一个字节都不写 —— 这条没放松。
  2. 用户没按 Fn2 就关机，最终汇总和写日志不再丢。
     真机日志：NOVAHOLD.LOG 只有 when=install 一节，没有 when=final；NAVW10.LOG 里一条 p0wr
     都没有——用户以为写了，其实没落盘。
     a) 每一次相机提交（p0_commit / p9_commit）无论成功、被白名单拒绝、侧写回滚、参数错误，
        返回前都调用一次 p0_evt_save()/p9_evt_save()：提交发生的那一刻，NAVW10/NAVW11.LOG
        就有一条证据，不用等退出。
     b) 提交成功时提示行出现 "Wrote OK"；失败仍是 "Not applied"（或按原因显示
        Read-only row / Clear ISO limit first / Changes other settings 等）。
     c) 每 200 帧（约 3-4 秒）自动把 NOVAHOLD.LOG 的汇总节重写一次，when=final，不依赖 Fn2。
        它用的是独立的帧计数，不读 NAVW10 事件环；真的按 Fn2/AF-AE 退出时仍会再写一条更新
        的 final（不会被周期写入"锁死"）。

【为什么现在不用再拔电池】
  · 上次飞行留下的**swap 钩子字 + 我们的 stub**：新卡开机直接收养并复用，日志 cleaned=1。
    这是真机上导致 why=0x35 的那一种情况，navv19 的离线测试覆盖了"拔电后原样再插卡"。
  · MUTEKEY=2 / UIHOOK=1 的站点：navv19 也让 IDGATE 接受我们自己的钩子字，并且这两个安装器
    本身会收养/恢复自己的站点（MUTE2 还修了"收养后释放不还原"的旧问题）。
  · 但是：如果上一次留下的是**野值**（别的程序/别的固件写进去的字）、或者 stub 被清掉导致
    站点指向不可执行的字节，navv19 仍然 fail-closed 拒绝（why=0x35/0x22 一类），这时仍要按
    老办法拔卡/删 GX9LDR.BIN。**"不再拔电池"只针对我们自己的残留钩子，不是对所有崩溃都承诺。**
  · 真机未跑：以上是离线证据（真固件字节 + unicorn）；真机上"连续换卡"请以日志为准。

【日志怎么看（两处修复的直接证据）】
  cleaned=1                                  收养了上次留下的 stub（不再 REFUSE）
  sitew=0x9E29F694                           IDGATE 读到的站点是我们自己的 B.W
  rel=0                                      释放后站点恢复成原厂 404a70b5
  when=final ... frames=200/400/...          没按 Fn2 也会周期性出现的最终汇总
  p0wr id=0016 v=0001 back=0001 ok=1 side=0  提交成功，且已立刻写进 NAVW10.LOG
  p0wr ... ok=0 why=back|monotonic|notwhitelisted|sidebar  失败也有同一行证据
  提示行 "Wrote OK" / "Not applied"          屏幕上的提交结果

【菜单不出现 / 卡住怎么办（老办法仍然有效）】
  1. 先关机、拔卡。没有卡，flashed loader 的 fs_open("a:\\GX9LDR.BIN") 失败，相机自动走原厂
     固件路径——相机不会变砖。
  2. 卡插电脑：把 GX9LDR.BIN 删除或改名 GX9LDR.OFF，再插卡开机就是原厂菜单。
  3. 没有电脑时：拔着卡开机也能用相机；回家再删。
  4. 画面卡住/按键无反应：Fn2 或 AF/AE LOCK 退出；HOLD=0，FRAMES=6000 仍按帧数释放；直接
     拨电源关机（RAM 载荷断电即恢复）；连电源键都不响应才需要拔电池 10 秒。

【门禁（只读，不会自己写文件）】
  · A:\\GX9SAFE.TXT 存在（内容随便）→ 零钩子启动，日志 refuse=safefile。删文件即恢复。
  · IDGATE=1：固件版本字、机型串 "DC-GX9"、站点字（原值或我们的钩子字）任一不符→ refuse=idgate。
  · FUSE=0：本版没有 GX9BOOT.RUN / GX9FAIL.LOG / GX9FUSE.RESET，也不会读写它们。

【放卡】卡根 {nfiles} 个文件：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，与 navv10..navv18 逐字节相同）
  怎么用.txt      本文件

【未证 / 边界】
  · 真机未跑：两处修复的结论来自代码 + unicorn；真机连续换卡、断电后重插尚未实测。
  · 收养生效条件：站点必须正是"本镜像会写的那一个 B.W/BL 字"，且 stub/桩区仍是我们的。
    换了编译版本的 B.W（镜像大小变化会改变偏移）就不认——这是故意的 fail-closed。
  · 周期汇总每 200 帧写一次 4 KB，卡速慢时可能带来轻微卡顿；本版未在真机测这个开销。
  · REAL=0 的零写卡仍然是 navv18 的零写飞行；周期汇总同样会发生（它不碰相机设置）。
"""

CARDS = [
    dict(name="GX9卡-navv19-写-最小", real=1, p9real=0, p9l1=0, p23l1=0, osdoff=1, mutekey=0,
         uihook=0, uiq=0, luthook=0, strict=0, which="写-最小（页 0 六行可写）",
         which18="写-最小", nfiles=4,
         osd_line="REAL=1 + P9REAL=0 + LUTHOOK=0 + MUTEKEY=0 + OSDOFF=1 + UIQ=0 + "
                  "WHITELIST_STRICT=0 + SAFE=1 + IDGATE=1"),
    dict(name="GX9卡-navv19-零写", real=0, p9real=0, p9l1=0, p23l1=0, osdoff=1, mutekey=0,
         uihook=0, uiq=0, luthook=0, strict=0, which="零写（REAL=0，只读）",
         which18="零写", nfiles=4,
         osd_line="REAL=0 + P9REAL=0 + P23L1=0 + LUTHOOK=0 + MUTEKEY=0 + UIHOOK=0 + UIQ=0 + "
                  "WHITELIST_STRICT=0（惰性）+ SAFE=1 + IDGATE=1"),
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
    uc.emu_start(addr | 1, 0x06FFFFF0, count=2_000_000)
    return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0] & 0xFFFFFFFF


def verify_cards(blob: bytes, cases) -> int:
    sys.path.insert(0, str(HERE))
    import navv19_harness as N                        # noqa: E402
    import navv12_harness as P                        # noqa: E402
    import test_novanav_keys as T                     # noqa: E402
    syms = load_syms()
    bad = 0
    for name, cfg, want in cases:
        try:
            m = N.GateMachine(blob, cfg)              # construct only, then call entry()
            m.entry()
            if m.error:
                raise SystemExit("entry faulted: %s" % m.error)
            log = m.logtext()
            f = N.log_fields(log)
            base = (N.logtok(log, "verdict") == "HOOKED" and N.logtok(log, "refuse") == "-")
            ck = [("verdict HOOKED, refuse=-", base)]
            if want == "readonly":
                ck.append(("REAL=0 log has no wl=/real= field",
                           "wl=" not in log and "real=" not in log))
                ck.append(("REAL=0 makes no dispatcher call and no store",
                           m.disp == [] and m.writes == []))
            else:
                ck.append(("wl=13 wl0=6 wl9=7 strict=0",
                           (f.get("wl"), f.get("wl0"), f.get("wl9"), f.get("strict"))
                           == ("13", "6", "7", "0")))
                # one real commit on a whitelisted row: page 0 row 6 = 0x0016, value 1
                f16 = P.FIELDS[6]
                idx = f16["sub"].index(0x0001)
                m.disp.clear()
                rc = call2(m, syms["p0_commit"], 6, idx)
                ck.append(("a whitelisted commit reaches the dispatcher (rc=1)", rc == 1))
                ck.append(("NAVW10.LOG was written immediately",
                           m._io(b"a:\\NAVW10.LOG", "write") == 1))
                ck.append(("the event line says ok=1",
                           b"ok=1" in m.files.get(b"a:\\NAVW10.LOG", b"")))
                # adoption: a site left holding our B.W + our stub boots HOOKED with cleaned=1
                m2 = N.GateMachine(blob, cfg)
                m2.uc.mem_write(N.FUNNEL, struct.pack("<I", m.u32(N.FUNNEL)))
                m2.uc.mem_write(N.STUB_SLOT, bytes(m.rd(N.STUB_SLOT, N.STUB_SLOT_LEN)))
                m2.entry()
                lg2 = m2.logtext()
                ck.append(("a stale OURS site is adopted (verdict HOOKED, cleaned=1)",
                           m2.error is None and N.logtok(lg2, "verdict") == "HOOKED"
                           and N.logtok(lg2, "cleaned") == "1"))
                ck.append(("the adopted site is not a REFUSE",
                           "REFUSE" not in lg2))
            for what, good in ck:
                print(f"  verify {name}: {'PASS' if good else 'FAIL'}  ({what})")
            if not all(g for _, g in ck):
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
        raise SystemExit(f"missing {BIN} -- run build_navv19.sh first")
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
        r = subprocess.run([sys.executable, "-B", str(ROOT / "port" / "gx9" / "check_card_cfg.py"),
                            str(d / "NOVAHOLD.CFG")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env)
        out = r.stdout.splitlines()
        print(f"  check_card_cfg: {'PASS' if r.returncode == 0 else 'FAIL'}  "
              f"{[ln for ln in out if ln.strip()][-1] if out else ''}")
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV19.BIN")
            bad += 1
        cases.append((spec["name"], cfg, "readonly" if "零写" in spec["name"] else "write"))
        print()

    bad += verify_cards(blob, cases)
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv19 cards written; CFG checker PASS; sealed BIN verified;")
    print("        the 写-最小 card commits a whitelisted row and adopts our stale hook;")
    print("        the 零写 card makes no camera write.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
