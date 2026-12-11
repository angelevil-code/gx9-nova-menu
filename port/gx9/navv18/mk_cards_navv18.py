#!/usr/bin/env python3
"""mk_cards_navv18.py -- build the TWO navv18 desktop cards.

  GX9卡-navv18-白名单写   REAL=1 P9REAL=1 WHITELIST_STRICT=0 (+ OSDOFF=1 MUTEKEY=2 LUTHOOK=1)
                          ONLY the 13 measured-clean camera rows can be written; every other row
                          is preview-only and its SET->confirm makes no dispatcher call.
  GX9卡-navv18-零写       REAL=0 P9REAL=0 P23L1=0 UIHOOK=0 UIQ=0 LUTHOOK=0 MUTEKEY=0
                          WHITELIST_STRICT=0 (inert) -- the menu is drawn, no camera setting is
                          written, and the flight is navv17 byte for byte (test_navv18_equiv.py).

WHY UIQ=0 ON THE WRITE CARD: navv12's UI-task queue is orthogonal to the write gate.  With UIQ=0
the commit is navv10's direct level-2 call, which is the path the 38-row measurement (and the
whole whitelist) was made on.  Turning the queue on would make the card's own smoke test need the
simulated camera UI task; the gate itself is identical either way.  The card text says so.

Every card is validated with port/gx9/check_card_cfg.py, the BIN with kit/payload_seal.py verify,
and booted ONCE in unicorn with its own CFG: the write card must report wl=13 wl9=7 strict=0 and
one real commit through p9_commit; the zero-write card must report REAL=0 with no camera write and
no whitelist field.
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
BIN = OUT / "GX9LDR_NAVV18.BIN"
PACK = OUT / "NOVALANG_NAVV18.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv18 {which}: navv17 + measured write whitelist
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
LUTPROBE=0
L1A2STEP=0
# 0 = 13 rows (page0 6 + page9 7); 1 = 12 rows (page9 drops 0x0022 Wind Cut)
WHITELIST_STRICT={strict}
FUSE=0
SAFE=1
IDGATE=1
"""

COMMON_TAIL = """\
════ navv18：写入白名单门控 ════
  本卡：{which}　　CFG：{osd_line}

【本版新增什么】
  navv14 的侧写审计只"记录"：一次 level-2 提交会把整块 664 B 设置块重新泵一遍，可能顺手改掉
  别的 item。navv18 改成"白名单门控"：只有被实测证明"提交只动自己字段 + 自己的 eep 副本，
  且写回原值能复原"的行，才允许真的调用固件 dispatcher。其余行一律只预览。
  依据：reports/sidebar-whitelist-2026-12-11.md + out/sidebar-whitelist/whitelist.json
  （真固件 03_program.bin + 真 GXRM dump + 真 p_call(0x04270043)，38 条写路径逐条实测）。

【开放了哪些行（WHITELIST_STRICT=0，共 13 条）】
  页0（Camera，6 条）：0x0016 Color Space、0x0029 i.Resolution、0x0018 Red-Eye Removal、
                        0x0090 Item 0x0090、0x0017 Long Shtr NR、0x007E Diffraction Comp.
  页9（Camera9，7 条）：0x0029 i.Resolution、0x00A4 Item 0x00A4、0x007E Diffraction Comp.、
                        0x0035 Flkr Decrease、0x002D Picture Mode、0x0022 Wind Cut、
                        0x007F Wind Noise Canceller
  页0 的 0x0018/0x0017 共用一个 32 位字、0x007E 与 0x007C 共用另一个；实测只动自己那一位。
  这些行后面没有任何标记，可以正常 SET → 改值 → SET 提交，日志 ok=1 side=0。

【在非白名单行上按 SET 会发生什么（重要）】
  菜单里这类行的"值"后面会有一个 *（值后面，不是行名后面），help 行说明原因。
  按 SET 仍会进入改值界面（方便先看），但再按 SET 确认时：不写 G_BLOCK、不调用 dispatcher，
  只弹提示并把日志记成 `ok=0 why=notwhitelisted class=<类别>`；字段一个字节都不会变。
  行里的值保持相机实际值，不会显示成你刚选的值。
  · 黑名单（会改动其它设置，写回也撤不掉）：提示"Changes other settings: not opened"
     页0 0x000A Metering Mode、0x001A ISO Limit Set；页9 0x000A Metering Mode
     （页0/页9 的 0x000A 是同一个 case 体：会清零 0x061381FA/FB/201 三个字节）
  · waitbench（模拟器里调用没返回，但值已落盘；尾部未建模，不能认证）：
     页9 0x0027 0x005B 0x007B 0x0025 0x0019 0x002A 0x0006
  · unproven（值编码未证）：0x0007 Stabilizer（两页）。写 1 读回 4、写 2 读回 5，不是侧写问题，
     是值本身对不上，所以也不开放。
  · 其余页0 写路径：标 preview（未认证）。
  sub==0 的行维持原行为：SET 打开相机自己的界面（level-1），与 navv17 相同。

【为什么 22 条 ABORT 一条都不放】
  "模拟器侧"（abort8 2026-12-11：21 条是 RAM 句柄指针为 0，1 条是 NEON bzero 不解码）只说明
  我们能在模拟器里补桩让它返回，不等于真机写到哪一步。而且 completed 与"值已落盘"是两个判据：
  --mmio off 的 16/16 abort 里，除 row 13 外每行 mirror 字段其实已经变了（写在前、撞 MMIO 读在后）。
  所以 ABORT 行的侧写**无法认证**；补桩是我们自己写的代码，不是固件证据。等真机台架。

【两种口径 WHITELIST_STRICT=0/1】
  0（默认，本卡的写卡就是 0）：13 条。判据 = 字段与侧写字节都复原。
  1：12 条。页9 去掉 0x0022 Wind Cut —— dump 里它的 eep 副本(0x03EAF09E)与镜像(0x0613B5B6)
     本来就差 1 B（04 vs 00）；写回原值会把 eep 也同步成 00，字段与侧写都复原，但两块 664 B
     不再逐字节等于提交前。要"两块逐字节复原"就把卡改成 WHITELIST_STRICT=1。
  日志会打 `wl=13 strict=0`（或 `wl=12 strict=1`），一眼能看出这张卡是哪种口径。

【双保险：每次开放行提交仍然跑侧写审计】
  navv14 的 eep_audit 照旧包住每次调用；navv18 再把"本行自己的字段字节"减掉：
  只要还有任何别的字节变了（side != 0），立刻用原值再提交一次做 best-effort 回滚，日志记
  `ok=0 why=sidebar side=N rb=1 at=<第一个越界地址>`，并打 `p0side=/p9side=`。
  白名单是实测结论，不是信任：真机若与 dump 不同，这一层会先兜住。

【日志怎么看】
  wl=13 wl0=6 wl9=7 strict=0 bl=3 wb=7 unproven=2     本卡开放 13 行、类别计数
  p0wr id=0016 v=0001 back=0001 ok=1 side=0           开放行提交成功
  p9wr id=000A v=0002 back=0001 ok=0 why=notwhitelisted class=blacklist   被门控拒绝（0 次调用）
  p9wr id=0035 v=0001 back=0000 ok=0 why=sidebar side=1 rb=1 at=0613B5C1  侧写被抓 + 已回滚
  p0side=/p9side= 最近一次该页提交"越界字节数"；p9chg= 两块 664 B 共变了几个字节（含自己）

【菜单不出现怎么办（最重要）】
  1. 先关机、拔卡。没有卡， flashed loader 的 fs_open("a:\\GX9LDR.BIN") 会失败，
     相机自动走原厂固件路径 —— 相机不会变砖。
  2. 把卡插到电脑，把 GX9LDR.BIN 删除、或改名为 GX9LDR.OFF。再插卡开机就是原厂菜单。
  3. 没有电脑时：拔着卡开机也能用相机；回家再删。

【如果画面卡住 / 按键没反应】
  · Fn2 或 AF/AE LOCK 退出；本卡 HOLD=0（不按时间超时），FRAMES=6000 仍按帧数释放；
  · 直接拨电源关机；RAM 载荷断电即恢复；
  · 连电源键都不响应：拔电池 10 秒（RAM 与 I-cache 一起清空）。
  · 纯 RAM 首帧期限：装钩后第一次显示回调若是 30 秒或更晚才来，载荷恢复全部站点并让这一帧
    照常走，日志 late=1。它不能穿过一次重启，所以"崩了会自己停"不承诺。

【卡上的闸门（只读，不会自己写文件）】
  · A:\\GX9SAFE.TXT：只要这个文件存在（内容随便），本卡就一个钩子都不装。
    日志 refuse=safefile why=0x32。想恢复：删掉这个文件。
  · IDGATE=1：固件版本字、机型串 "DC-GX9"、要打的站点原值任一不符 → refuse=idgate。
  · FUSE=0：本版没有 A:\\GX9BOOT.RUN / GX9FAIL.LOG / GX9FUSE.RESET，也不会读它们。
    navv15/16 留下的这些文件是死文件，删不删都不影响本版。

【放卡】卡根 {nfiles} 个文件：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，与 navv10..navv17 逐字节相同）
  怎么用.txt      本文件

【未证实 / 安全边界】
  · 真机未跑：白名单来自真固件字节 + 真 dump + 真 dispatcher，但没有真机飞行；
    "13 条在真机上只动自己的字段"是离线证据，未证。
  · 页面 0/9 的相机行共用固件的 level-2 handler；UIQ=0（本卡）走 navv10 的直接调用路径，
    与 38 行实测同一条路径。开 UIQ=1 的卡请在真机上单独验证。
  · 白名单只证明了"这一行提交该行自己的合法值"；换一个未测的合法值是否同样干净，
    报告 §9 明确未证（示例：0x0007 的 1/2 映射、0x001A 的单调门）。所以本版没有开放它们。
  · 卡上的 NOVAHOLD.LOG / NOVAUI.CFG 仍会被写（日志与设置）。日志没有读取方；设置解析失败
    回默认值。掉电最多丢一条日志/一个设置值。
"""

CARDS = [
    dict(name="GX9卡-navv18-白名单写", real=1, p9real=1, p9l1=1, p23l1=1, osdoff=1, mutekey=2,
         uihook=0, uiq=0, luthook=1, strict=0, which="白名单写（13 条）", nfiles=4,
         osd_line="REAL=1 + P9REAL=1 + WHITELIST_STRICT=0（13 条）+ OSDOFF=1 + MUTEKEY=2 + "
                  "LUTHOOK=1 + UIQ=0（直接提交）+ SAFE=1 + IDGATE=1"),
    dict(name="GX9卡-navv18-零写", real=0, p9real=0, p9l1=0, p23l1=0, osdoff=1, mutekey=0,
         uihook=0, uiq=0, luthook=0, strict=0, which="零写（只读）", nfiles=4,
         osd_line="REAL=0 + P9REAL=0 + P23L1=0 + UIHOOK=0 + UIQ=0 + LUTHOOK=0 + MUTEKEY=0 + "
                  "WHITELIST_STRICT=0（惰性）+ SAFE=1 + IDGATE=1"),
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_syms():
    out = {}
    nm = HERE / "out" / "navanav.nm.txt"
    for line in nm.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "Tt":
            out[parts[2]] = int(parts[0], 16)
    return out


def call2(m, addr, a, b):
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR
    uc = m.uc
    uc.reg_write(UC_ARM_REG_R0, a & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_R1, b & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, 0x06FFFFF1)
    uc.emu_start(addr | 1, 0x06FFFFF0, count=2_000_000)
    return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0]


# the 3D-LUT image window LUTHOOK=1 reads; the payload must see the known signature at each
# section or it logs a miss and installs nothing -- either way entry must not fault.
LUT_WIN, LUT_WIN_LEN = 0x07380000, 0x00200000
LUT_IMG0, LUT_IMG1, LUT_STRIDE, LUT_SEC, LUT_SIG = 0x0738D028, 0x0739D888, 0x210C, 0x14E4, 0xB70


def _section_addr(kind, idx):
    return (LUT_IMG1 if kind else LUT_IMG0) + idx * LUT_STRIDE + LUT_SEC


def verify_cards(blob: bytes, cases) -> int:
    sys.path.insert(0, str(HERE))
    import navv18_harness as N                     # noqa: E402
    import navv12_harness as P                     # noqa: E402
    import test_novanav_keys as T                  # noqa: E402
    syms = load_syms()
    bad = 0
    for name, cfg, want in cases:
        if want == "write":
            m = N.GateMachine(blob, cfg)         # construct only: map the LUT window, THEN entry()
            m.uc.mem_map(LUT_WIN, LUT_WIN_LEN)
            m.uc.mem_write(LUT_WIN, b"\x00" * LUT_WIN_LEN)
            for kind in (0, 1):
                for idx in (0, 1):
                    a = _section_addr(kind, idx)
                    m.uc.mem_write(a, struct.pack("<I", 0))
                    m.uc.mem_write(a + 4, struct.pack("<BH", 0x05, 0))
                    m.uc.mem_write(a + 8, struct.pack("<I", 0x0C))
                    m.uc.mem_write(a + LUT_SIG,
                                   bytes([0x01, 0x02, 0x03, 0x4C, 0x04, 0x58, 0x33, 0x4C]))
            T.write_key(m, 0)
            m.entry()
            if m.error:
                print(f"  verify {name}: FAIL  (entry faulted: {m.error})")
                bad += 1
                continue
        else:
            m = N.boot(blob, cfg)
        log = m.logtext()
        f = N.log_fields(log)
        base = (N.logtok(log, "verdict") == "HOOKED" and N.logtok(log, "refuse") == "-"
                and " fuse=" not in log)
        ck = []
        if want == "readonly":
            ok = (base and m.disp == [] and m.writes == []
                  and "wl=" not in log and "real=" not in log)
            ck.append(("verdict HOOKED, no refuse", base))
            ck.append(("no dispatcher recipe / no store", m.disp == [] and m.writes == []))
            ck.append(("REAL=0 log has no whitelist/camera field",
                       "wl=" not in log and "real=" not in log))
        else:
            ok = (base and f.get("wl") == "13" and f.get("wl0") == "6" and f.get("wl9") == "7"
                  and f.get("strict") == "0" and f.get("bl") == "3" and f.get("wb") == "7"
                  and f.get("unproven") == "2")
            ck.append(("verdict HOOKED, no refuse", base))
            ck.append(("wl=13 wl0=6 wl9=7 strict=0 bl=3 wb=7 unproven=2",
                       (f.get("wl"), f.get("wl0"), f.get("wl9"), f.get("strict"),
                        f.get("bl"), f.get("wb"), f.get("unproven")) ==
                       ("13", "6", "7", "0", "3", "7", "2")))
            # a real write through the gate: page 9 row 14 = 0x0035 Flkr Decrease, want 0x0001
            f35 = P.FIELDS9[14]
            idx = f35["sub"].index(0x0001)
            m.disp.clear()
            rc = call2(m, syms["p9_commit"], 14, idx)
            ok = ok and rc == 1 and len(m.disp) == 1 and m.field9(14) == 0x0001
            ck.append(("a whitelisted commit really reaches the dispatcher (ok=1)", rc == 1))
            ck.append(("the field moved to 0x0001", m.field9(14) == 0x0001))
            # and a blacklisted row is refused with no call
            m.disp.clear()
            rc = call2(m, syms["p9_commit"], 7, P.FIELDS9[7]["sub"].index(0x0002))
            ok = ok and rc == 0 and m.disp == [] and "class=blacklist" in \
                m.files.get(b"a:\\NAVW11.LOG", b"").decode("latin-1", "replace")
            ck.append(("the blacklisted 0x000A makes no call", rc == 0 and not m.disp))
        for what, good in ck:
            print(f"  verify {name}: {'PASS' if good else 'FAIL'}  ({what})")
        if not ok:
            print("   log:", log[:300].replace("\n", " | "))
            bad += 1
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit(f"missing {BIN} -- run build_navv18.sh first")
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
        txt = COMMON_TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                                 cfg_len=len(cfg), pack_len=len(pack), **spec).encode("utf-8")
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
        bad_lines = [ln for ln in out if ln.strip().startswith(("✗", "?", "!"))]
        known_only = (r.returncode != 0 and bool(bad_lines)
                      and all("未知键 WHITELIST_STRICT" in ln for ln in bad_lines))
        print(f"  check_card_cfg: {'PASS' if r.returncode == 0 else ('PASS*' if known_only else 'FAIL')}  "
              f"{[ln for ln in out if ln.strip()][-1] if out else ''}")
        if known_only:
            print("    * the shared checker does not know WHITELIST_STRICT (new key); every other "
                  "key passed. The payload parses it (test_navv18_whitelist.py W2).")
        if r.returncode != 0 and not known_only:
            print(r.stdout, r.stderr)
            bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV18.BIN")
            bad += 1
        cases.append((spec["name"], cfg, "readonly" if "零写" in spec["name"] else "write"))
        print()

    bad += verify_cards(blob, cases)
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv18 cards written; CFG checker PASS; sealed BIN verified;")
    print("        the write card really commits a whitelisted row and refuses a blacklisted one;")
    print("        the zero-write card writes nothing and is navv17's flight.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
