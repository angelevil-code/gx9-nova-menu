#!/usr/bin/env python3
"""mk_cards_navv20.py -- build the TWO navv20 desktop cards.

  GX9卡-navv20-LUT        REAL=0 LUTHOOK=1 LUTPROBE=0
                          the LUT engine: both apply branches are patched; the dispatcher path gets
                          flags 0x07 / value 0 / mode 7 / nodes / signature, the alternate
                          fixed-image path (LR 0x0403E07A) is reset to flags 0 / value 0 / mode 0.
  GX9卡-navv20-LUT探针    REAL=0 LUTHOOK=0 LUTPROBE=1
                          the OBSERVE-ONLY probe: the same two branches are patched, but the relay
                          writes NO section on either path; it records the first 8 distinct apply
                          LRs (lutlr=) and the four known sections, so the real camera can prove
                          which apply path fires and in what ratio.

Both cards: REAL=0 (no camera setting is written), the six key masks, OSDOFF=1, MUTEKEY=0,
UIHOOK=0, UIQ=0, SAFE=1, IDGATE=1, FUSE=0.  Every card is validated with
port/gx9/check_card_cfg.py (exit 0, all six key masks present), the BIN with kit/payload_seal.py,
and the CFG is booted in unicorn: both branches must be installed, the log fields must be the
expected ones, and neither card may write a LUT section.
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
BIN = OUT / "GX9LDR_NAVV20.BIN"
PACK = OUT / "NOVALANG_NAVV20.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv20 {which}: LUT apply dispatched by the caller's LR
HOOK=1
DRAW=1
PROBE=0
FRAMES=6000
HOLD=0
SETTLE=3000
OSDOFF=1
MUTEKEY=0
REAL={real}
P9REAL=0
P9L1=0
P23L1=0
P0L1=1
KEYADDR=0x062191A8
KEY_UP=0x08
KEY_PREV=0x40
KEY_DOWN=0x10
KEY_NEXT=0x20
KEY_SET=0x1000
KEY_BACK=0x480
UIHOOK=0
UIQ=0
UITEST=0
LUTHOOK={luthook}
LUTPROBE={lutprobe}
L1A2STEP=0
# 0 = 13 rows (page0 6 + page9 7); 1 = 12 rows (page9 drops 0x0022 Wind Cut)
WHITELIST_STRICT=0
FUSE=0
SAFE=1
IDGATE=1
"""

# the six masks the task requires (and the four the shared checker insists on)
SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARD_TAIL = """════ navv20：LUT 按调用者 LR 分流（回放/固定图像不套 LUT）════
  本卡：{which}
  CFG：{osd_line}

【这次改了什么（只有 LUT 一处，其余与 navv19 相同）】
  navv19 的 LUT 钩子只装了固件里的**一条** apply 入口：0x0403F31E `bl 0x0403E990`（取景/拍照的
  dispatcher 路径，apply 拿到的返回地址是 0x0403F322）。固件里 apply 其实有**两条**入口，第二条是
  0x0403F7B6 `b.w 0x0403E990`（备用固定图像路径：回放/自动回看预览）。那条路径在 0x0403F71E 里
  先 `pop {{r4,r5,r6,lr}}` 再**尾跳**到 apply，所以 apply 入口的 LR 仍然是 0x0403E07A。
  navv20 把两条 4 字节分支都指到同一个 8 字节跳板（0x03E9F0EC），relay 按 LR 分流：
    LR&~1 == 0x0403E07A  → 固定图像路径：把该 image 的 section 恢复原厂
                            flags=0 / value=0 / mode=0，dcache_clean(sec, 0xC20)，
                            **绝不写 sec+0x000**（固件已在那里放 unit 0/1），然后照常调 apply；
    其它（0x0403F322）   → dispatcher 路径：照 navv19 写 flags=0x07 / value=0 / mode=7 /
                            729 节点 / 签名，然后调 apply。
  日志：apbl= dispatcher 路径写入次数、apfix= 固定图像路径被清空的次数、lutf= relay 总进入次数。
  LUTPROBE=1 时另打 lutlrn=（去重后的 LR 个数，最多 8）和 lutlr=（前 8 个不同 LR，逗号分隔），
  这是真机上确认"两条路径各占多少"的直接证据。

【栈约束（为什么 relay 是汇编）】
  apply 钩子的栈非常小——对方在钩子里加局部变量把菜单卡死过。所以 navv20 的 relay（lut_relay.S）
  **零栈帧**：不 push/pop、不 sub sp、没有局部变量、不写 r4-r11、不改 LR，也没有任何 bl/blx
  （dcache 清理是内联的 DCCMVCC 循环），最后用 `bx` 尾跳到 apply。check_navv20.py 与
  test_navv20_lutlr.py 都从链接后的字节上复核这一条。

【两张卡怎么用（都只读：REAL=0，不动相机设置）】
  · GX9卡-navv20-LUT（LUTHOOK=1 LUTPROBE=0）：先跑这张，确认 LUT 引擎在两条路径上都装上了。
    日志看：luthook=1 lutst=1 lutobs=0 apbl= / apfix= / lutf=。
  · GX9卡-navv20-LUT探针（LUTHOOK=0 LUTPROBE=1）：只观察，不写任何 LUT section（日志 lutobs=1、
    apbl=0、apfix=0）。进菜单/取景/回放各停几秒，日志的 lutlr= 应出现
    0x0403F322（dispatcher）和 0x0403E07A（固定图像）两个值，lutlrn=2；这就是两条路径的现场证据。
    **注意**：探针卡为了让 LUTHOOK=0 也能看到 LR，会装同两个只读观察钩子（navv20 的语义扩展：
    LUTPROBE=1 会装钩子但 relay 不写 section）。它仍会改 2×4 字节固件指令 + 8 字节跳板（RAM 内），
    不写 LUT section、不写相机设置。要绝对零代码改写：把本卡 CFG 的 LUTPROBE 改成 0。
  · 卡住/画面不动：Fn2 或 AF/AE LOCK 退出；直接断电；拔卡开机即原厂。删卡上的 GX9LDR.BIN 就恢复。

【日志字段（只有 LUTPROBE/LUTHOOK 至少一个非 0 时才出现）】
  lutprobe= / luthook=   卡片的请求
  lutst=                 安装结果：1=装上，0x6x=失败码（0x6B=第二条 apply 入口字节不符）
  lutobs=                1=只观察（LUTHOOK=0 + LUTPROBE=1）
  lutf=                  relay 进入次数（两条路径都算）
  lutr= / apbl=          dispatcher 路径写入次数（同一个计数，apbl= 是对外名字）
  apfix=                 固定图像路径被恢复原厂的次数
  lutlrn= / lutlr=       LUTPROBE=1：去重后的 LR 个数 / 前 8 个 LR（0x0403F322、0x0403E07A）
  lutrel=                释放结果（0=两条分支都恢复，0x72=有一条已不是我们的字）
  lutk0i0…lutk1i1=       四个已知 section 的只读快照（LUTPROBE=1）

【放卡】卡根 {nfiles} 个文件：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B
  NOVALANG.BIN   {pack_len:,} B（中文语言包，与 navv10..navv19 逐字节相同）
  怎么用.txt      本文件

【未证 / 边界】
  · 真机未跑：两条路径的 LR 值来自真固件反汇编 + unicorn；"回放不染色"是离线证据
    （LR=0x0403E07A 时 section 被清成 flags0/value0/mode0、节点/签名/unit 一个字节没动、
    apply 入口看到 mode=0）。真机上请以日志 lutlr=/apfix= 和回放画面为准。
  · 若某次开机第二条入口的字节被别的补丁改过，install 会 fail-closed（lutst=0x6B），一个字节
    都不写，LUT 引擎不生效但菜单照常。
"""

CARDS = [
    dict(name="GX9卡-navv20-LUT", real=0, luthook=1, lutprobe=0,
         which="LUT 引擎（REAL=0 + LUTHOOK=1 + LUTPROBE=0）", nfiles=4,
         osd_line="REAL=0 + LUTHOOK=1 + LUTPROBE=0 + OSDOFF=1 + MUTEKEY=0 + UIQ=0 + "
                  "WHITELIST_STRICT=0 + SAFE=1 + IDGATE=1"),
    dict(name="GX9卡-navv20-LUT探针", real=0, luthook=0, lutprobe=1,
         which="LUT 观察探针（REAL=0 + LUTHOOK=0 + LUTPROBE=1）", nfiles=4,
         osd_line="REAL=0 + LUTHOOK=0 + LUTPROBE=1 + OSDOFF=1 + MUTEKEY=0 + UIQ=0 + "
                  "WHITELIST_STRICT=0 + SAFE=1 + IDGATE=1"),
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


class LMachine:
    """navv19's GateMachine + the two LUT image windows (the payload reads them at init)."""

    def __init__(self, payload, cfg):
        sys.path.insert(0, str(HERE.parent / "navv19"))
        import navv19_harness as N
        self.N = N
        self.m = N.GateMachine(payload, cfg)
        uc = self.m.uc
        uc.mem_map(0x07380000, 0x00200000)
        uc.mem_write(0x07380000, b"\x00" * 0x00200000)
        self.lut_writes = []
        from unicorn import UC_HOOK_MEM_WRITE
        uc.hook_add(UC_HOOK_MEM_WRITE, self._w, begin=0x07380000, end=0x0757FFFF)

    def _w(self, uc, access, address, size, value, user):
        self.lut_writes.append((address, size))

    def __getattr__(self, name):
        return getattr(self.m, name)

    def run(self):
        self.m.entry()
        if self.m.error:
            raise SystemExit("entry faulted: %s" % self.m.error)
        return self


def logkv(text, key):
    for tok in text.replace("\r", "\n").replace("\n", " ").split(" "):
        if tok.startswith(key + "="):
            return tok.split("=", 1)[1].split(",")
    return []


def verify_cards(blob: bytes, cases) -> int:
    syms = load_syms()
    bad = 0
    for name, cfg, want in cases:
        m = LMachine(blob, cfg).run()
        try:
            log = m.logtext()
            ok = [("verdict HOOKED", logkv(log, "verdict") == ["HOOKED"]),
                  ("site A patched", m.u32(0x0403F31E) != 0xFB37F7FF),
                  ("site B patched", m.u32(0x0403F7B6) != 0xB8EBF7FF),
                  ("trampoline installed", m.u32(0x03E9F0EC) == 0xF000F8DF),
                  ("lutprobe= matches the card", logkv(log, "lutprobe") == [str(want[0])]),
                  ("luthook= matches the card", logkv(log, "luthook") == [str(want[1])]),
                  ("lutst=1", logkv(log, "lutst") == ["1"]),
                  ("lutobs= matches the card", logkv(log, "lutobs") == [str(1 - want[1])]),
                  ("apbl=0 (no engine write)", logkv(log, "apbl") == ["0"]),
                  ("apfix=0 (no fixed-image reset)", logkv(log, "apfix") == ["0"]),
                  ("no LUT section was written", not m.lut_writes)]
            for what, good in ok:
                print(f"  verify {name}: {'PASS' if good else 'FAIL'}  ({what})")
            if not all(g for _, g in ok):
                print("   log:", log[:300].replace("\n", " | "))
                bad += 1
        except Exception as exc:                      # noqa: BLE001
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
        raise SystemExit(f"missing {BIN} -- run build_navv20.sh first")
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
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV20.BIN")
            bad += 1
        cases.append((spec["name"], cfg, (spec["lutprobe"], spec["luthook"])))
        print()

    bad += verify_cards(blob, cases)
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv20 cards written; CFG checker PASS; sealed BIN verified;")
    print("        both cards install BOTH LUT apply branches;")
    print("        the probe card is observe-only (lutobs=1, apbl=apfix=0, no section write).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
