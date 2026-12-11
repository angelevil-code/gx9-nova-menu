#!/usr/bin/env python3
"""mk_cards_navv15.py -- build the three navv15 desktop cards from out/.

  GX9卡-navv15-全功能     OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1 UIHOOK=1 UIQ=1 LUTHOOK=1
                          FUSE=1 SAFE=1 IDGATE=1
                          everything navv14 could do, with the three gates ON.
  GX9卡-navv15-零写       REAL=0 P9REAL=0 P23L1=0 UIHOOK=0 UIQ=0 LUTPROBE=0 LUTHOOK=0 MUTEKEY=0
                          FUSE=1 SAFE=1 IDGATE=1
                          the read-only card: the menu is still drawn (the swap hook and the OSD
                          plane are what put it on screen) but NOT ONE camera setting is written --
                          no level-1 open, no level-2 commit, no page-0/page-9 model, no UI hook.
  GX9卡-navv15-熔断测试   the 全功能 card PLUS a pre-planted A:\\GX9BOOT.RUN with fail_count=3.
                          Its whole job is to prove the fuse refuses: insert it and the payload
                          installs nothing and logs refuse=fuse why=0x31 fail=3 stage=3.  The
                          stage is deliberately 0 (NONE) in the planted file, so the refusal can
                          only come from fail_count -- not from a stage the test also set.

The card contract is novahold's, unchanged: a:\\GX9LDR.BIN (sealed) + a:\\NOVAHOLD.CFG +
a:\\NOVALANG.BIN (+ 怎么用.txt).  Every card is validated with port/gx9/check_card_cfg.py and the
BIN with kit/payload_seal.py verify.

usage: python port/gx9/navv15/mk_cards_navv15.py [--desktop DIR] [--force]
exit 0 = all three cards written and validated.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import struct
import subprocess
import sys
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV15.BIN"
PACK = OUT / "NOVALANG_NAVV15.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

# ---- the fuse file, byte for byte the layout in fuse.h (README 2.1 has the arithmetic) ----------
FUSE_LEN = 64
FUSE_MAGIC = 0x46395847          # "GX9F"
FUSE_VERSION = 1
STAGE_NONE, STAGE_ARMED, STAGE_READY, STAGE_REFUSED, STAGE_SAFE = 0, 1, 2, 3, 4


def fuse_bytes(magic=FUSE_MAGIC, ver=FUSE_VERSION, boot=0, fail=0, stage=STAGE_NONE, seq=0) -> bytes:
    b = bytearray(FUSE_LEN)
    struct.pack_into("<I", b, 0x00, magic)
    struct.pack_into("<H", b, 0x04, ver)
    struct.pack_into("<H", b, 0x06, boot)
    struct.pack_into("<H", b, 0x08, fail)
    struct.pack_into("<H", b, 0x0a, stage)
    struct.pack_into("<I", b, 0x0c, seq)
    struct.pack_into("<I", b, 0x10, zlib.crc32(bytes(b[0x00:0x10])) & 0xFFFFFFFF)
    return bytes(b)


CFG = """# navv15 {which}：navv14 + 崩溃熔断(FUSE) + 安全模式(SAFE) + 装前身份闸门(IDGATE)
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
LUTPROBE={lutprobe}
L1A2STEP=0
# navv15 三个闸门（默认都是 1；全 0 时与 navv14 逐字节等价）
FUSE={fuse}
SAFE={safe}
IDGATE={idgate}
"""

COMMON_TAIL = """
════ navv15：navv14 + 崩溃熔断(FUSE) + 安全模式(SAFE) + 装前身份闸门(IDGATE) ════
  本卡：{which}　　CFG：{osd_line}

【navv15 三个闸门（默认全开）】
  FUSE=1    卡上 A:\\GX9BOOT.RUN 是崩溃熔断计数器（64 B）：
              · 全新卡 → 先写 stage=1(ARMED) 再装钩子；画出第一帧菜单后写 stage=2(READY)、fail=0
              · 上一次 ARMED 却没到 READY（死机/断电）→ 下一次开机 fail_count+1
              · fail_count >= 3 → 一个钩子都不装，日志 refuse=fuse why=0x31 stage=3
              · 文件损坏（CRC/magic 不对、长度不对）→ 直接按 fail_count=3 处理（保守）
              · 文件写不进去（只读卡/写失败）→ 也拒绝：不装、不碰固件
              → 熔断以后要恢复：**删掉卡上的 GX9BOOT.RUN**（或换一张卡）。状态在卡上，不在相机里。
              → 用不同卡测熔断没有意义：换卡就是换计数器；**要用同一张卡连续开机才算数**。
  SAFE=1    卡根放一个 A:\\GX9SAFE.TXT（内容随便，空文件也行）→ 零钩子启动，
             日志 refuse=safefile why=0x32 stage=4。SAFE=0 可关掉这条（FUSE 仍然生效）。
  IDGATE=1  装钩子前断言：固件版本字 0x03F60002 ∈ {{0x0151, 0x0154}}、机型串 "DC-GX9" 在
             0x03F1C020、0x0407D030 是已知字（官方 fff75dfc / 我们 1.54 的 21f6e6ff）、
             以及"这一飞要装的站点"仍是已知原值。任一不符 → 不装，日志 refuse=idgate why=0x33..0x36。
             （站点有：0x0480A442 交换漏斗 / 0x041B5C2C 仅 MUTEKEY=2 / 0x03F6D5B4 仅 UIHOOK=1）

【日志新增字段】（只在三个开关至少一个非 0 时出现，所以全 0 时与 navv14 的日志逐字节相同）
  fuse=1 boot=N fail=N stage=N refuse=-
  refuse= 是**唯一的原因码**：- / fuse / safefile / idgate；具体是哪一条看 why=（0x31..0x36）。

【零写的含义】「零写」卡 = 一块相机设置都不写（REAL=0 P9REAL=0 P23L1=0 UIHOOK=0 UIQ=0
  LUTPROBE=0 LUTHOOK=0 MUTEKEY=0）。它仍然要装**交换漏斗**那把钩子并关掉 OSD 平面，
  否则菜单根本画不出来 —— 那是显示路径，不是设置路径。

【回退旧版（重要）】
  跑过 navv14/navv15 之后，若要回到 navv11/navv12 的卡：**先关机重启，再插旧卡**。
  原因：旧版主钩子安装会检查 loader 槽 +76..+103 必须全 FF；新版本在 +84 留了 LUT 跳板，
  旧版会 fail-closed REFUSE（不写任何字节，安全，但 SWAP 冻结不生效）。
  反向（旧版先跑 → 再跑 navv15）没问题：navv15 会 adopt 旧槽。

【未证实（真机没跑过）】
  · 全部结论来自固件字节 + RAM dump + unicorn；**navv15 没有真机飞行**。
  · 熔断文件在真机 FS 上的读写/回读是否如模拟器一样可靠：**未证**（离线只证逻辑）。
  · IDGATE 的四个地址在真机上的值：版本字与机型串来自 stock 1.51 的 03_program.bin（A 级），
    0x0407D030 的 1.54 钩子字来自 firmware-delta-1.54（A 级），但**没有真机日志**。

【放卡】卡根 {nfiles} 个文件：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，与 navv10..navv14 逐字节相同）
  怎么用.txt      本文件
{extra}"""

CARDS = [
    dict(name="GX9卡-navv15-全功能", real=1, p9real=1, p9l1=1, p23l1=1, osdoff=1, mutekey=2,
         uihook=1, uiq=1, luthook=1, lutprobe=0, fuse=1, safe=1, idgate=1, which="全功能",
         nfiles=4, extra="",
         osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1 + UIHOOK=1 + UIQ=1 + LUTHOOK=1 + "
                  "FUSE=1 + SAFE=1 + IDGATE=1"),
    dict(name="GX9卡-navv15-零写", real=0, p9real=0, p9l1=0, p23l1=0, osdoff=1, mutekey=0,
         uihook=0, uiq=0, luthook=0, lutprobe=0, fuse=1, safe=1, idgate=1, which="零写（只读）",
         nfiles=4, extra="",
         osd_line="REAL=0 + P9REAL=0 + P23L1=0 + UIHOOK=0 + UIQ=0 + LUTHOOK=0 + MUTEKEY=0 + "
                  "FUSE=1 + SAFE=1 + IDGATE=1"),
    dict(name="GX9卡-navv15-熔断测试", real=1, p9real=1, p9l1=1, p23l1=1, osdoff=1, mutekey=2,
         uihook=1, uiq=1, luthook=1, lutprobe=0, fuse=1, safe=1, idgate=1,
         which="熔断测试（故意 fail_count=3）", nfiles=5,
         extra="  GX9BOOT.RUN   64 B（**故意预置 fail_count=3**：这一飞应当一个钩子都不装）\n",
         osd_line="与全功能相同 + 卡上预置 GX9BOOT.RUN(fail_count=3)"),
]

FUSE_TEST_README = """
【这张卡是干什么的】
  卡上的 GX9BOOT.RUN 被**故意**预置成 fail_count=3、stage=0(NONE)，其余与「全功能」卡完全一样。
  正确的行为是：插卡 → **什么都不装** → 日志 refuse=fuse why=0x31 boot=1 fail=3 stage=3，
  画面保持相机原样（不接管屏幕）。这就是"载荷一装就崩时还能救"的那道门。

  验证完要恢复：把卡上的 GX9BOOT.RUN 删掉（或把 fail 改小）。只要它还写着 fail>=3，这张卡就
  永远拒绝 —— 这是设计，不是故障。
"""


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()



# ---- the 3D-LUT image window the full-function card's LUTHOOK=1 reads ---------------------------
# navv14's LUT suite (test_navv14_lut.py) plants the same four section headers; without them
# lut3d_init() would read an unmapped address and the flight would fault.  Only the full-function
# card needs this: the other two never reach them (LUTHOOK=0, or the gate refuses first).
LUT_WIN, LUT_WIN_LEN = 0x07380000, 0x00200000
LUT_IMG0, LUT_IMG1, LUT_STRIDE, LUT_SEC, LUT_SIG = 0x0738D028, 0x0739D888, 0x210C, 0x14E4, 0xB70


def _section_addr(kind, idx):
    return (LUT_IMG1 if kind else LUT_IMG0) + idx * LUT_STRIDE + LUT_SEC


class FullCardMachine:                        # built lazily; see verify_cards()
    @staticmethod
    def make(P, blob, cfg, syms):
        m = P.UiMachine(blob, cfg, syms=syms)
        uc = m.uc
        uc.mem_map(LUT_WIN, LUT_WIN_LEN)
        uc.mem_write(LUT_WIN, b"\x00" * LUT_WIN_LEN)
        for kind in (0, 1):
            for idx in (0, 1):
                a = _section_addr(kind, idx)
                uc.mem_write(a, struct.pack("<I", 0))                 # unit
                uc.mem_write(a + 4, struct.pack("<BH", 0x05, 0))      # flags / value
                uc.mem_write(a + 8, struct.pack("<I", 0x0C))          # mode
                uc.mem_write(a + LUT_SIG,
                             bytes([0x01, 0x02, 0x03, 0x4C, 0x04, 0x58, 0x33, 0x4C]))
        return m


def verify_cards(blob: bytes, cases) -> int:
    """Boot each DELIVERED card's CFG (and the fuse-test card's file) in unicorn and check the one
    promise that card makes.  A card pack that was only hashed and never flown is not verified."""
    sys.path.insert(0, str(HERE))
    import navv15_harness as N                     # noqa: E402
    import navv12_harness as P                     # noqa: E402  (UiMachine: the msg stubs)
    syms = {}
    nm = HERE / "out" / "navanav.nm.txt"
    for line in nm.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "Tt":
            syms[parts[2]] = int(parts[0], 16)
    bad = 0
    for name, cfg, extra_files, want in cases:
        if want == "full":
            # the full-function card arms UIHOOK=1, whose wake tick calls the camera's msg_send;
            # UiMachine is the harness that stubs msg_recv/msg_send (navv12's own suites do the
            # same), and the LUT window is planted because LUTHOOK=1 reads it.
            m = FullCardMachine.make(P, blob, cfg, syms)
            import test_novanav_keys as T
            T.write_key(m, 0)
            m.entry()
        else:
            m = N.boot(blob, cfg, files=extra_files, audit=True)
        la = m.logtext()

        def tok(k, text=la):
            return N.logtok(text, k)

        if want == "fuse":
            ok = (tok("verdict") == "REFUSE" and tok("refuse") == "fuse"
                  and tok("why") == "0x00000031" and tok("fail") == "3" and tok("stage") == "3"
                  and m.outside_payload() == [] and m.u32(N.FUNNEL) == N.FUNNEL_ORIG
                  and m.stub_bytes() == b"\xff" * N.STUB_SLOT_LEN)
            print(f"  verify {name}: refuse=fuse why=0x31 fail=3 stage=3, zero firmware stores -> "
                  f"{'PASS' if ok else 'FAIL'}")
        elif want == "readonly":
            ok = (tok("verdict") == "HOOKED" and m.disp == [] and m.writes == []
                  and m.u32(N.FUNNEL) != N.FUNNEL_ORIG and m.fuse_file() is not None
                  and N.fuse_unpack(m.fuse_file())["stage"] == N.STAGE_READY)
            print(f"  verify {name}: HOOKED, 0 dispatcher calls, 0 settings stores, fuse READY -> "
                  f"{'PASS' if ok else 'FAIL'}  (disp={len(m.disp)} writes={len(m.writes)})")
        else:                                         # "full": everything on, nothing refused
            ff = m.files.get(N.FUSE_PATH)
            ok = (tok("verdict") == "HOOKED" and tok("refuse") == "-" and tok("fuse") == "1"
                  and m.u32(N.FUNNEL) != N.FUNNEL_ORIG and ff is not None
                  and N.fuse_unpack(bytes(ff))["stage"] == N.STAGE_READY)
            print(f"  verify {name}: HOOKED, gates on, fuse READY -> {'PASS' if ok else 'FAIL'}")
        if not ok:
            print("   log:", la[:200].replace("\n", " | "))
            bad += 1
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit(f"missing {BIN} -- run build_navv15.sh first")
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    size = int.from_bytes(blob[4:8], "little")
    if len(blob) != size + TRAILER or blob[size:size + 4] != b"GX9S":
        raise SystemExit(f"not the sealed artefact: {len(blob)} B, size word {size}, "
                         f"trailer {blob[size:size + 4]!r}")
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify", str(BIN)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("kit/payload_seal.py verify failed on the card BIN")
    pack = PACK.read_bytes()
    if len(pack) != PACK_LEN or sha(PACK) != PACK_SHA:
        raise SystemExit(f"the language pack is {len(pack)} B {sha(PACK)} -- want {PACK_LEN} B {PACK_SHA}")
    print(f"artefact {BIN.name}: {len(blob):,} B (raw {size:,} + {TRAILER}) sha256={sha(BIN)}")
    print(f"pack     {PACK.name}: {len(pack):,} B sha256={sha(PACK)}\n")

    bad = 0
    verify_cases = []
    for spec in CARDS:
        d = desk / spec["name"]
        cfg = CFG.format(**spec).encode("utf-8")
        extra = spec.get("extra", "")
        tail = FUSE_TEST_README if "熔断" in spec["name"] else ""
        txt = (COMMON_TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                                  cfg_len=len(cfg), pack_len=len(pack), **spec) + tail).encode("utf-8")
        if len(cfg) > 512:
            print(f"  x the CFG is {len(cfg)} B (the payload truncates over 512)")
            bad += 1
            continue
        if d.exists() and not a.force:
            print(f"  ! {d} already exists -- left alone (use --force to replace)")
            continue
        d.mkdir(parents=True, exist_ok=True)
        (d / "GX9LDR.BIN").write_bytes(blob)
        (d / "NOVAHOLD.CFG").write_bytes(cfg)
        (d / "NOVALANG.BIN").write_bytes(pack)
        (d / "怎么用.txt").write_bytes(txt)
        extra_files = []
        planted = {}
        if "熔断" in spec["name"]:
            fz = fuse_bytes(boot=3, fail=3, stage=STAGE_NONE, seq=3)
            assert len(fz) == FUSE_LEN
            (d / "GX9BOOT.RUN").write_bytes(fz)
            planted = {b"a:\\GX9BOOT.RUN": fz}
            extra_files.append(("GX9BOOT.RUN", len(fz), sha(d / "GX9BOOT.RUN")))
        want = "fuse" if "熔断" in spec["name"] else ("readonly" if "零写" in spec["name"] else "full")
        verify_cases.append((spec["name"], cfg, planted, want))
        print(f"=== {spec['name']}")
        print(f"  GX9LDR.BIN   {len(blob):,} B  sha256={sha(d / 'GX9LDR.BIN')}")
        print(f"  NOVAHOLD.CFG {len(cfg)} B  {spec['osd_line']}")
        print(f"  NOVALANG.BIN {len(pack):,} B  sha256={sha(d / 'NOVALANG.BIN')}")
        print(f"  怎么用.txt    {len(txt):,} B")
        for nm, ln, h in extra_files:
            print(f"  {nm:<12} {ln} B  sha256={h}  (fail_count=3 on purpose)")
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
        print(f"  FUSE/SAFE/IDGATE all spelled: "
              f"{all(k in cfg.decode() for k in ('FUSE=', 'SAFE=', 'IDGATE='))}")
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV15.BIN")
            bad += 1
        print()
    bad += verify_cards(blob, verify_cases)
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- three navv15 cards written; CFG checker PASS; sealed BIN verified;")
    print("        every card flown once in unicorn with its own CFG;")
    print("        the fuse-test card carries the pre-planted fail_count=3 record")
    return 0


if __name__ == "__main__":
    sys.exit(main())
