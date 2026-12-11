#!/usr/bin/env python3
"""mk_cards_navv16.py -- build the three navv16 desktop cards from out/.

  GX9卡-navv16-全功能     OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1 UIHOOK=1 UIQ=1 LUTHOOK=1
                          FUSE=1 SAFE=1 IDGATE=1
  GX9卡-navv16-零写       REAL=0 P9REAL=0 P23L1=0 UIHOOK=0 UIQ=0 LUTPROBE=0 LUTHOOK=0 MUTEKEY=0
                          FUSE=1 SAFE=1 IDGATE=1  (the menu is drawn, no camera setting is written)
  GX9卡-navv16-熔断测试   the 全功能 card PLUS a pre-planted DUAL-SLOT record fail=3 and a
                          GX9FAIL.LOG with three 0x0001 rows.  Its whole job is to prove the fuse
                          refuses: zero hooks, zero card writes, refuse=fuse why=0x31 fail=3.

The card contract is novahold's, unchanged: a:\\GX9LDR.BIN (sealed) + a:\\NOVAHOLD.CFG +
a:\\NOVALANG.BIN (+ 怎么用.txt).  Every card is validated with port/gx9/check_card_cfg.py, the BIN
with kit/payload_seal.py verify, and every card is booted ONCE in unicorn with its own CFG.

usage: python port/gx9/navv16/mk_cards_navv16.py [--desktop DIR] [--force]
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
BIN = OUT / "GX9LDR_NAVV16.BIN"
PACK = OUT / "NOVALANG_NAVV16.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

# ---- the on-card fuse format, byte for byte the layout in fuse.h ------------------------------
FUSE_LEN = 128
FUSE_SLOT_LEN = 64
FUSE_PATH = b"a:\\GX9BOOT.RUN"
LOG_PATH = b"a:\\GX9FAIL.LOG"
FUSE_MAGIC = 0x46395847
FUSE_VERSION = 2
STAGE_NONE, STAGE_ARMED, STAGE_READY = 0, 1, 2
LOG_ROW = 16
LOG_ARMED = 0x0001


def slot_bytes(*, boot=0, fail=0, stage=STAGE_NONE, seq=0) -> bytes:
    b = bytearray(FUSE_SLOT_LEN)
    struct.pack_into("<I", b, 0x00, FUSE_MAGIC)
    struct.pack_into("<H", b, 0x04, FUSE_VERSION)
    struct.pack_into("<H", b, 0x06, boot)
    struct.pack_into("<H", b, 0x08, fail)
    struct.pack_into("<H", b, 0x0a, stage)
    struct.pack_into("<I", b, 0x0c, seq)
    struct.pack_into("<I", b, 0x10, zlib.crc32(bytes(b[0x00:0x10])) & 0xFFFFFFFF)
    struct.pack_into("<I", b, 0x3c, zlib.crc32(bytes(b[0x00:0x3c])) & 0xFFFFFFFF)
    return bytes(b)


def fuse_bytes(boot=3, fail=3, stage=STAGE_NONE, seq=3) -> bytes:
    """BOTH slots carry the same planted record: 'pre-planted dual-slot fail=3'."""
    s = slot_bytes(boot=boot, fail=fail, stage=stage, seq=seq)
    return s + s


def log_row(seq: int, code: int) -> bytes:
    b = bytearray(LOG_ROW)
    struct.pack_into("<I", b, 0x00, seq)
    struct.pack_into("<H", b, 0x04, code)
    struct.pack_into("<I", b, 0x08, zlib.crc32(bytes(b[0x00:0x08])) & 0xFFFFFFFF)
    return bytes(b)


CFG = """# navv16 {which}：navv15 + 重做的崩溃熔断(FUSE，双槽/失败账本/显式复位) + SAFE + IDGATE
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
KEY_DOWN=0x10
KEY_SET=0x1000
KEY_BACK=0x480
UIHOOK={uihook}
UIQ={uiq}
UITEST=0
LUTHOOK={luthook}
LUTPROBE={lutprobe}
L1A2STEP=0
# navv16 三个闸门（默认都是 1）
FUSE={fuse}
SAFE={safe}
IDGATE={idgate}
"""

COMMON_TAIL = """
════ navv16：navv15 + 重做的崩溃熔断（双槽 / 失败账本 / 显式复位）════
  本卡：{which}　　CFG：{osd_line}

【熔断在卡上占三个文件（都只在 FUSE=1 时使用）】
  A:\\GX9BOOT.RUN   128 B = 两个 64 B 槽（A 在 +0x00，B 在 +0x40），每槽
                   magic("GX9F")/ver(2)/boot/fail/stage/seq/crc32/+0x3c 封口。
                   写：永远写"当前不活跃"的那个槽，另一个槽原样抄过去；写完回读全部 128 B
                   并逐字节比对，成功才算提交。一个槽写坏，另一个仍可读出来。
                   读：两槽都验 CRC，取 seq 大的有效槽。
  A:\\GX9FAIL.LOG   只追加的失败账本，每行 16 B：seq / code / pad / crc32 / 0。
                   code=0x0001 表示"装了钩但没到第一帧"；code=0xFFFF 是复位标记。
  A:\\GX9FUSE.RESET 复位文件：卡根放这个文件（内容随便，空文件也行），下一次开机就会
                   清空计数、把 RESET 改名成 GX9FUSE.RESET.DONE，然后正常装钩。

【熔断规则（FUSE=1）】
  · 每次"装了钩但没到第一帧 READY"记一次失败（同一份 ARMED 记录只记一次，不会重复计费）。
  · 失败数 = max(记录里的 fail, 账本里上一次 RESET 之后的失败行数) + 本次待记的 ARMED。
  · 连续 3 次失败 → 之后每次开机都**一个钩子都不装**，零固件写，日志：
        refuse=fuse why=0x31 fail=3 ...
        refuse=fuse reset=put GX9FUSE.RESET on card
  · 复位：把 GX9FUSE.RESET 放到卡根，再开机。**不需要删 GX9BOOT.RUN，也不需要读卡器。**
  · 双槽两个都读不出来（0 字节/半截/CRC 不对）→ 记 CORRUPT：
        本轮不装钩（安全），但**不写永久拒绝**；同时立刻重置成全新记录，下一轮正常装。
        这是 navv16 与 navv15 最大的差别：一次写坏不再永久锁死。
  · 写失败（只读卡/写丢/close 失败/账本写不进）→ 本轮不装钩，但不写永久拒绝标记；
        下一次正常开机照常工作。
  · DRAW=0（合法配置，不画第一帧，没有可观测的 READY）→ 熔断**完全不参与**：
        日志 fuse=skipped why=nodraw，不读不写熔断文件，连开多少次都不会自锁。
  · FUSE=0 → 三个熔断文件连读都不读。
  · 旧 navv15 的 64 B GX9BOOT.RUN 仍会被读取（fail=3 的卡不会被升级悄悄放行），
        第一次提交时自动迁移成 128 B 双槽。

【SAFE=1】卡根放 A:\\GX9SAFE.TXT（内容随便）→ 零钩子，日志 refuse=safefile why=0x32。
           SAFE 仍然优先于 FUSE；SAFE 拒绝不写任何熔断文件（计数保留在原地）。
【IDGATE=1】装钩前断言固件版本字 ∈ {{0x0151,0x0154}}、机型串 "DC-GX9" 在 0x03F1C020、
           0x0407D030 是已知字，以及这一飞要装的站点仍是已知原值。任一不符 → refuse=idgate。
           身份拒绝不写熔断文件、也不会永久拒绝。

【放卡】卡根 {nfiles} 个文件：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，与 navv10..navv15 逐字节相同）
  怎么用.txt      本文件
{extra}
【未证实（真机没跑过）】
  · 全部结论来自固件字节 + RAM dump + unicorn；navv16 没有真机飞行。
  · 真机 FAT 的 fs_close 是否等价于 fsync 仍未证（A8）；双槽把"一次写坏"的代价降为
    "一次安全空飞 + 自动复位"，但不能证明掉电瞬间的原子性（该 FS 无 fs_sync、open 会截断）。
  · 跨卡不共享计数：换一张卡就是新的 3 次预算（固有，见 README 8）。
"""

FUSE_TEST_README = """
【这张卡是干什么的】
  卡上的 GX9BOOT.RUN 被**故意**预置成双槽 fail=3、stage=0(NONE)，GX9FAIL.LOG 里也有 3 条
  code=0x0001 的失败行。正确的行为是：插卡 → **什么都不装** → 零固件写、零卡写，日志
      refuse=fuse why=0x31 boot=4 fail=3 stage=0
      refuse=fuse reset=put GX9FUSE.RESET on card
  画面保持相机原样（不接管屏幕）。

  验证完要恢复：在卡根放一个 GX9FUSE.RESET（内容随便）再开机即可；不需要删 GX9BOOT.RUN。
  只要不复位，这张卡就会一直拒绝 —— 这是设计，不是故障。
"""

CARDS = [
    dict(name="GX9卡-navv16-全功能", real=1, p9real=1, p9l1=1, p23l1=1, osdoff=1, mutekey=2,
         uihook=1, uiq=1, luthook=1, lutprobe=0, fuse=1, safe=1, idgate=1, which="全功能",
         nfiles=4, extra="",
         osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1 + UIHOOK=1 + UIQ=1 + LUTHOOK=1 + "
                  "FUSE=1 + SAFE=1 + IDGATE=1"),
    dict(name="GX9卡-navv16-零写", real=0, p9real=0, p9l1=0, p23l1=0, osdoff=1, mutekey=0,
         uihook=0, uiq=0, luthook=0, lutprobe=0, fuse=1, safe=1, idgate=1, which="零写（只读）",
         nfiles=4, extra="",
         osd_line="REAL=0 + P9REAL=0 + P23L1=0 + UIHOOK=0 + UIQ=0 + LUTHOOK=0 + MUTEKEY=0 + "
                  "FUSE=1 + SAFE=1 + IDGATE=1"),
    dict(name="GX9卡-navv16-熔断测试", real=1, p9real=1, p9l1=1, p23l1=1, osdoff=1, mutekey=2,
         uihook=1, uiq=1, luthook=1, lutprobe=0, fuse=1, safe=1, idgate=1,
         which="熔断测试（故意预置双槽 fail=3）", nfiles=6,
         extra="  GX9BOOT.RUN   128 B（**双槽都预置 fail=3、stage=0**：这一飞应当零写零装）\n"
               "  GX9FAIL.LOG   48 B（3 条 code=0x0001 失败行，和记录互相印证）\n",
         osd_line="与全功能相同 + 卡上预置双槽 GX9BOOT.RUN(fail=3) + GX9FAIL.LOG(3 行)"),
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ---- the 3D-LUT image window the full-function card's LUTHOOK=1 reads ---------------------------
LUT_WIN, LUT_WIN_LEN = 0x07380000, 0x00200000
LUT_IMG0, LUT_IMG1, LUT_STRIDE, LUT_SEC, LUT_SIG = 0x0738D028, 0x0739D888, 0x210C, 0x14E4, 0xB70


def _section_addr(kind, idx):
    return (LUT_IMG1 if kind else LUT_IMG0) + idx * LUT_STRIDE + LUT_SEC


class FullCardMachine:
    @staticmethod
    def make(P, blob, cfg, syms):
        m = P.UiMachine(blob, cfg, syms=syms)
        uc = m.uc
        uc.mem_map(LUT_WIN, LUT_WIN_LEN)
        uc.mem_write(LUT_WIN, b"\x00" * LUT_WIN_LEN)
        for kind in (0, 1):
            for idx in (0, 1):
                a = _section_addr(kind, idx)
                uc.mem_write(a, struct.pack("<I", 0))
                uc.mem_write(a + 4, struct.pack("<BH", 0x05, 0))
                uc.mem_write(a + 8, struct.pack("<I", 0x0C))
                uc.mem_write(a + LUT_SIG,
                             bytes([0x01, 0x02, 0x03, 0x4C, 0x04, 0x58, 0x33, 0x4C]))
        return m


def verify_cards(blob: bytes, cases) -> int:
    """Boot each DELIVERED card's CFG in unicorn and check the one promise that card makes."""
    sys.path.insert(0, str(HERE))
    import navv16_harness as N                     # noqa: E402
    import navv12_harness as P                     # noqa: E402
    syms = {}
    nm = HERE / "out" / "navanav.nm.txt"
    for line in nm.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "Tt":
            syms[parts[2]] = int(parts[0], 16)
    bad = 0
    for name, cfg, extra_files, want in cases:
        if want == "full":
            m = FullCardMachine.make(P, blob, cfg, syms)
            import test_novanav_keys as T
            T.write_key(m, 0)
            m.entry()
            la = m.logtext()
            ff = m.files.get(N.FUSE_PATH)
            ok = (N.logtok(la, "verdict") == "HOOKED" and N.logtok(la, "refuse") == "-"
                  and N.logtok(la, "fuse") == "1"
                  and m.u32(N.FUNNEL) != N.FUNNEL_ORIG and ff is not None
                  and N.fuse_read(bytes(ff)) is not None
                  and N.fuse_read(bytes(ff))[1]["stage"] == N.STAGE_READY)
            print(f"  verify {name}: HOOKED, gates on, fuse READY -> "
                  f"{'PASS' if ok else 'FAIL'}")
        else:
            m = N.boot(blob, cfg, files=extra_files, audit=True)
            la = m.logtext()
            if want == "fuse":
                f0 = extra_files.get(N.FUSE_PATH)
                l0 = extra_files.get(N.LOG_PATH)
                ok = (N.logtok(la, "verdict") == "REFUSE"
                      and N.logtok(la, "refuse") == "fuse"
                      and N.logtok(la, "why") == "0x00000031"
                      and N.logtok(la, "fail") == "3"
                      and N.logtok(la, "stage") == "0"
                      and m.outside_payload() == []
                      and m.u32(N.FUNNEL) == N.FUNNEL_ORIG
                      and m.stub_bytes() == b"\xff" * N.STUB_SLOT_LEN
                      and m.fuse_file() == f0 and m.log_file() == l0)
                print(f"  verify {name}: refuse=fuse why=0x31 fail=3 stage=0, "
                      f"zero firmware/card writes -> {'PASS' if ok else 'FAIL'}")
            else:                                       # "readonly"
                ff = m.files.get(N.FUSE_PATH)
                ok = (N.logtok(la, "verdict") == "HOOKED" and m.disp == [] and m.writes == []
                      and m.u32(N.FUNNEL) != N.FUNNEL_ORIG and ff is not None
                      and N.fuse_read(bytes(ff))[1]["stage"] == N.STAGE_READY)
                print(f"  verify {name}: HOOKED, 0 dispatcher calls, 0 settings stores, "
                      f"fuse READY -> {'PASS' if ok else 'FAIL'}  (disp={len(m.disp)} "
                      f"writes={len(m.writes)})")
        if not ok:
            print("   log:", la[:220].replace("\n", " | "))
            bad += 1
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit(f"missing {BIN} -- run build_navv16.sh first")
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
    verify_cases = []
    for spec in CARDS:
        d = desk / spec["name"]
        cfg = CFG.format(**spec).encode("utf-8")
        extra = spec.get("extra", "")
        tail = FUSE_TEST_README if "熔断" in spec["name"] else ""
        txt = (COMMON_TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                                  cfg_len=len(cfg), pack_len=len(pack), **spec)
               + tail).encode("utf-8")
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
            fz = fuse_bytes()
            lz = log_row(1, LOG_ARMED) + log_row(2, LOG_ARMED) + log_row(3, LOG_ARMED)
            assert len(fz) == FUSE_LEN and len(lz) == 3 * LOG_ROW
            (d / "GX9BOOT.RUN").write_bytes(fz)
            (d / "GX9FAIL.LOG").write_bytes(lz)
            planted = {FUSE_PATH: fz, LOG_PATH: lz}
            extra_files.append(("GX9BOOT.RUN", len(fz), sha(d / "GX9BOOT.RUN")))
            extra_files.append(("GX9FAIL.LOG", len(lz), sha(d / "GX9FAIL.LOG")))
        want = "fuse" if "熔断" in spec["name"] else ("readonly" if "零写" in spec["name"]
                                                      else "full")
        verify_cases.append((spec["name"], cfg, planted, want))
        print(f"=== {spec['name']}")
        print(f"  GX9LDR.BIN   {len(blob):,} B  sha256={sha(d / 'GX9LDR.BIN')}")
        print(f"  NOVAHOLD.CFG {len(cfg)} B  {spec['osd_line']}")
        print(f"  NOVALANG.BIN {len(pack):,} B  sha256={sha(d / 'NOVALANG.BIN')}")
        print(f"  怎么用.txt    {len(txt):,} B")
        for nm, ln, h in extra_files:
            print(f"  {nm:<12} {ln} B  sha256={h}  (planted: dual-slot fail=3)")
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
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV16.BIN")
            bad += 1
        print()
    bad += verify_cards(blob, verify_cases)
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- three navv16 cards written; CFG checker PASS; sealed BIN verified;")
    print("        every card flown once in unicorn with its own CFG;")
    print("        the fuse-test card carries a dual-slot fail=3 record AND a 3-row ledger")
    return 0


if __name__ == "__main__":
    sys.exit(main())
