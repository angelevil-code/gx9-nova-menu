#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mk_lut_cards.py -- build "one look = one card" directories from out/luts/<look>/NOVALUT.BIN.

    python tools/mk_lut_cards.py                       # the two trial cards on the Desktop
    python tools/mk_lut_cards.py --looks kodak-2383,mono-high-contrast
    python tools/mk_lut_cards.py --all                 # all 12 looks (12 cards)
    python tools/mk_lut_cards.py --all --no-unicorn    # skip the offline boot test (faster)

WHY ONE LOOK PER CARD
    The payload reads exactly one path -- a:\\NOVALUT.BIN (lut_hook.h LUT_FILE_PATH).  There is no
    index file, no "select the Nth table", and the Looks menu's "LUT select" row is
    identity-vs-card, not a picker (nav_pages_v8.c:335).  So N looks = N cards; a card holds one
    NOVALUT.BIN.  Swapping the file on an SD card is equivalent, but keeping one directory per look
    makes it impossible to mix two looks up.

WHAT IS ON A CARD (same five files as the shipped navv28 cards)
    GX9LDR.BIN    out/GX9LDR_NAVV28.BIN, sealed, byte-identical to the released payload
    NOVAHOLD.CFG  AWAY=1 LUTHOOK=1 LUTSTR=4 REAL=0 ... (the navv28 LUT pass-through layout)
    NOVALUT.BIN   the look (2948 B, content-hash serial)
    NOVALANG.BIN  out/NOVALANG_NAVV28.BIN
    怎么做.txt     per-look instructions

CHECKS BEFORE A CARD IS WRITTEN
    payload sealed (kit/payload_seal.py verify) + sha256; language pack sha256; CFG passes
    port/gx9/navv28/check_cfg_navv28.py --profile lut; NOVALUT.BIN passes the payload's own
    parse_card() predicates and gen_lut_bin.py --inspect.  Unless --no-unicorn: the card boots in
    the navv28 unicorn harness, LUTHOOK=1 arms the engine, and the section's 729 nodes are compared
    with the card file node by node and the +0xB70 signature serial with the file's serial.
    That is OFFLINE evidence only -- nothing here has been on a camera.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import os
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "out"
LUTS = OUT / "luts"

PAYLOAD = OUT / "GX9LDR_NAVV28.BIN"
PAYLOAD_SHA = "3d3e56aa1430ae4e5824669a28da6d7488b710ee1c555ba862f9d727ae663f67"
LANG = OUT / "NOVALANG_NAVV28.BIN"
LANG_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
PAYLOAD_LEN = 268616
TRAILER = 40
CHECKER = ROOT / "port" / "gx9" / "navv28" / "check_cfg_navv28.py"
NAVV28 = ROOT / "port" / "gx9" / "navv28"

# same CFG as port/gx9/navv28/mk_cards_navv28.py (the shipped, hardware-verified LUT card),
# only the comment differs.  LUTHOOK=1 + LUTSTR=4: arm the engine with the card table itself.
CFG = """# navv28: AWAY = the LUT pass-through mode.  Only the keys below matter.
HOOK=1
DRAW=1
PROBE=0
FRAMES=6000
HOLD=0
SETTLE=3000
OSDOFF=1
MUTEKEY=0
REAL=0
P9REAL=0
P9L1=1
P23L1=1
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
LUTPROBE=0
LUTHOOK=1
LUTSTR=4
L1A2STEP=0
WHITELIST_STRICT=0
SUBMIT_GUARD=0
GUARD_WIN=1
GUARD_MEASURE=0
PSTYLE_PROBE=0
PSTYLE_ITEM=0x001F
PSTYLE_VALUE=0x0000
UNINSTALL=0
FUSE=0
SAFE=1
IDGATE=1
AWAY=1
"""

CARD_FILES = ("GX9LDR.BIN", "NOVAHOLD.CFG", "NOVALUT.BIN", "NOVALANG.BIN", "怎么做.txt")
TRIAL = ("kodak-2383", "mono-high-contrast")
CARD_LABEL = {
    # 12 original looks
    "kodak-2383": "柯达2383", "fuji-3510": "富士3510", "bleach-bypass": "漂白旁路",
    "teal-orange": "青橙", "warm-vintage": "暖褪色", "cool-cinema": "冷影院",
    "mono-high-contrast": "黑白硬", "mono-soft": "黑白柔", "lifted-fade": "褪色",
    "punchy": "浓郁", "portra-400": "波特拉", "cross-process": "交叉冲洗",
    # 36 looks added 2026-12-12 (out/luts/README.md lists the maths)
    "portra-160": "波特拉160", "portra-800": "波特拉800", "ektar-100": "埃克塔",
    "gold-200": "金200", "ultramax-400": "超能400", "colorplus-200": "彩加200",
    "superia-400": "超级400", "pro-400h": "400H", "velvia-50": "维尔维亚",
    "provia-100f": "普罗维亚", "astia-100f": "阿斯提亚", "classic-chrome": "经典铬",
    "classic-neg": "经典负", "eterna": "ETERNA", "agfa-vista-200": "爱克发",
    "acros-100": "ACROS", "neopan-1600": "NEOPAN",
    "teal-orange-deep": "重青橙", "bleach-cold": "冷漂白", "day-for-night": "日拍夜",
    "cool-shadow": "冷暗部", "warm-highlight": "暖高光", "green-cast": "绿偏色",
    "magenta-cast": "品红偏色",
    "cyanotype": "蓝晒", "infrared-false": "假色红外", "duotone-steel-amber": "双色钢珀",
    "high-key": "高调", "low-key": "低调", "faded-film": "重度褪色",
    "xpro-cold": "冷交叉", "xpro-green": "绿交叉",
    "mono-low-contrast": "黑白平", "sepia-tone": "棕褐", "selenium-tone": "硒调",
    "platinum-tone": "铂金",
}

PASS, FAIL = [], []


def say(*a):
    print(*a)


def ck(ok, what, detail=""):
    (PASS if ok else FAIL).append(what)
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", what,
                        ("  (" + str(detail) + ")") if detail != "" else ""))
    return bool(ok)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_c2n():
    spec = importlib.util.spec_from_file_location("cube2novalut", HERE / "cube2novalut.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def card_doc(look_id, label, lutbin, meta):
    zh = meta.get("zh", "")
    return """════ GX9 LUT 风格卡：{label} ════
  本卡的表：{look}（{zh}）
  卡表文件：NOVALUT.BIN  {nbytes} B  serial=0x{serial:08X}

【插卡后应该看到什么】
  1) 开机后取景画面 = 相机自己的实时取景，并且已经带上这个 look（不是我们的菜单）。
  2) 点一下 Fn2 进菜单，翻到 Looks 页，三行应当是：
         LUT On/Off      ON
         LUT select      Card file
         LUT strength    100%
     "LUT strength" 可以调：0 = 恒等（等于没 LUT）/ 25 / 50 / 75 / 100%。同一个 look 可以现场
     试不同强度（本轮有效，会存到卡上的 NOVAUI.CFG）。但注意：卡上的 NOVAHOLD.CFG 写了 LUTSTR=4，
     每次装机都会把强度重新设成 100%；要固定成别的档，改 NOVAHOLD.CFG 里的 LUTSTR=0..4。
  3) 再点一下 Fn2 回到取景；按住 Fn2 约 2 秒 = 退出载荷（屏幕显示 Restored: OK）。

【它和"反相测试卡"的关系】
  同一个 navv28 载荷、同一个 NOVALUT.BIN 格式，只是把表换成了这个 look。
  反相卡已真机验证"取景画面会按 section 里的表变化"；本 look 卡没有上机，
  所以第一次用请先拍一张对比：同一场景、同参数，插本卡拍一张，拔卡再拍一张。

【日志】（卡根 a:\\NOVAHOLD.LOG）
  应当有：away=1 awaystate=pass awaylut=1 luthook=1 lutcard=1 lutstr=4 lutsel=1
  lutf=/apbl= 会随固件调用 LUT apply 增长；退出后 restore=ok。
  lutcard=0 说明 NOVALUT.BIN 没被认出来（0x68 = 头/CRC 不对，0x69 = 节点越界），
  重新从本目录拷一份，不要改名。

【不要做的事】
  · 一张卡只放一套（本目录 5 个文件拷到 SD 卡根目录，不要放子目录、不要改名）。
  · 不要在相机菜单里改与 LUT 无关的设置来"对比 look"——一次只改一个变量。
  · 退出请用"按住 Fn2 2 秒"或直接拔卡（看门狗会还原）；不要带载拔电池。

【文件清单】
  GX9LDR.BIN   载荷（= out/GX9LDR_NAVV28.BIN，sealed）
  NOVAHOLD.CFG 开关（AWAY=1 LUTHOOK=1 LUTSTR=4 REAL=0）
  NOVALUT.BIN  本 look 的 3D LUT 表（2948 B）
  NOVALANG.BIN 语言包
  怎么做.txt    本文件
""".format(label=label, look=look_id, zh=zh, nbytes=len(lutbin),
           serial=meta.get("serial", 0))


def unicorn_check(blob, cfg, lutbin, look_id, c2n):
    """boot the card in the navv28 harness and check the section really carries this table."""
    sys.path.insert(0, str(NAVV28))
    import navv28_harness as H                                   # noqa: E402

    ok = True
    try:
        m = H.boot(blob, cfg, files={b"a:\\NOVALUT.BIN": lutbin})
        tk = lambda k: H.tok(m, k)                                # noqa: E731
        ok &= ck(tk("verdict") == "HOOKED", "unicorn: payload installs (verdict HOOKED)")
        ok &= ck(tk("away") == "1" and tk("awaystate") == "pass",
                 "unicorn: AWAY pass-through armed")
        ok &= ck(tk("awaylut") == "1", "unicorn: the LUT engine was armed at install")
        ok &= ck(tk("luthook") == "1" and tk("lutst") == "1", "unicorn: luthook=1 lutst=1")
        ok &= ck(tk("lutcard") == "1" and tk("lutstr") == "4",
                 "unicorn: lutcard=1 lutstr=4 (the card table at 100%)")
        sec = 0x0739D888 + 0x14E4
        raw = bytes(m.uc.mem_read(sec, 0xB78))
        ok &= ck(raw[4] == 0x07 and int.from_bytes(raw[8:12], "little") == 7,
                 "unicorn: image section flags=0x07 mode=7")
        nodes = struct.unpack("<1458H", raw[0x0C:0x0C + 2916])
        want = [(n[3], (n[5] & 63) | ((n[4] & 63) << 6)) for n in c2n.unpack(lutbin[32:])]
        got = [(nodes[2 * i], nodes[2 * i + 1]) for i in range(729)]
        ok &= ck(got == want, "unicorn: all 729 section nodes equal the card file's nodes")
        sig = raw[0xB70:0xB78]
        serial = (sig[0] | (sig[1] << 8) | (sig[2] << 16) | (sig[4] << 24))
        file_serial = struct.unpack_from("<I", lutbin, 24)[0]
        ok &= ck(serial == file_serial,
                 "unicorn: +0xB70 signature carries the file's serial",
                 "0x%08X" % serial)
        ok &= ck(sig[3:4] == b"L" and sig[6:8] == b"3L",
                 "unicorn: +0xB70 has the firmware's L*3L signature shape", sig)
    except Exception as exc:                                     # noqa: BLE001
        ok &= ck(False, "unicorn: card boots", "%s: %s" % (type(exc).__name__, exc))
    return ok


def strength_check(blob, base_cfg, lutbin, look_id, c2n):
    """LUTSTR=0..4 must work on THIS look: 0 = identity, 4 = the card table, 1..3 distinct blends."""
    sys.path.insert(0, str(NAVV28))
    import navv28_harness as H                                   # noqa: E402

    ok = True
    tables = {}
    try:
        for rung in range(5):
            cfg = base_cfg.replace(b"LUTSTR=4", b"LUTSTR=%d" % rung)
            m = H.boot(blob, cfg, files={b"a:\\NOVALUT.BIN": lutbin})
            raw = bytes(m.uc.mem_read(0x0739D888 + 0x14E4, 0xB78))
            tables[rung] = struct.unpack("<1458H", raw[0x0C:0x0C + 2916])
        ident = struct.unpack("<1458H", c2n.pack(c2n._identity_table()))
        card = struct.unpack("<1458H", lutbin[32:])
        ok &= ck(tables[0] == ident, "LUTSTR=0 on this look gives the identity table")
        ok &= ck(tables[4] == card, "LUTSTR=4 on this look gives the card table byte for byte")
        mid = [tables[r] for r in (1, 2, 3)]
        ok &= ck(all(t != tables[0] and t != tables[4] for t in mid)
                 and len(set(mid)) == 3,
                 "LUTSTR=1/2/3 give three distinct blends between identity and the look")
    except Exception as exc:                                     # noqa: BLE001
        ok &= ck(False, "LUTSTR sweep boots", "%s: %s" % (type(exc).__name__, exc))
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--looks", default=",".join(TRIAL))
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    ap.add_argument("--no-unicorn", action="store_true")
    a = ap.parse_args()

    if not LUTS.exists():
        raise SystemExit("missing %s -- run out/luts/build/mklooks.py first" % LUTS)
    ids = []
    if a.all:
        for line in (LUTS / "LOOKS.tsv").read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                ids.append(line.split("\t")[0])
    else:
        ids = [x.strip() for x in a.looks.split(",") if x.strip()]
    c2n = load_c2n()

    say("mk_lut_cards: %d card(s) -> %s" % (len(ids), a.desktop))
    say("\npreflight")
    ck(PAYLOAD.exists() and sha(PAYLOAD) == PAYLOAD_SHA,
       "payload is out/GX9LDR_NAVV28.BIN, unchanged", sha(PAYLOAD)[:16] if PAYLOAD.exists() else "")
    ck(PAYLOAD.exists() and PAYLOAD.stat().st_size == PAYLOAD_LEN,
       "payload is %d B" % PAYLOAD_LEN, PAYLOAD.stat().st_size if PAYLOAD.exists() else 0)
    ck(LANG.exists() and sha(LANG) == LANG_SHA, "language pack matches the shipped one",
       sha(LANG)[:16] if LANG.exists() else "")
    blob = PAYLOAD.read_bytes()
    r = subprocess.run([sys.executable, str(ROOT / "kit" / "payload_seal.py"), "verify", str(PAYLOAD)],
                       capture_output=True, text=True, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    ck(r.returncode == 0, "kit/payload_seal.py verify: PASS",
       [ln for ln in r.stdout.splitlines() if ln.strip()][-1] if r.stdout else "")
    lang = LANG.read_bytes()

    desktop = Path(a.desktop)
    if not desktop.exists():
        raise SystemExit("no such desktop: %s" % desktop)

    manifest = ["# LUT look cards  (tools/mk_lut_cards.py)", ""]
    strength_done = False
    for look_id in ids:
        d = LUTS / look_id
        lut_p = d / "NOVALUT.BIN"
        meta_p = Path(str(lut_p) + ".meta.json")
        say("\n=== %s" % look_id)
        if not lut_p.exists():
            ck(False, "NOVALUT.BIN exists", str(lut_p))
            continue
        lutbin = lut_p.read_bytes()
        p = c2n.parse(lutbin)
        ck(p["why"] == "ok", "NOVALUT.BIN passes parse_card (the payload's own validation)",
           p["why"])
        g = subprocess.run([sys.executable, str(ROOT / "tools" / "gen_lut_bin.py"),
                            "--inspect", str(lut_p)], capture_output=True, text=True)
        ck(g.returncode == 0, "gen_lut_bin.py --inspect accepts it")
        if meta_p.exists():
            import json
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            ck(meta.get("sha256") == hashlib.sha256(lutbin).hexdigest(),
               "sidecar sha256 matches")
        else:
            meta = {"serial": p["serial"], "zh": ""}
        label = CARD_LABEL.get(look_id, look_id)
        zh = ""
        for line in (LUTS / "LOOKS.tsv").read_text(encoding="utf-8").splitlines():
            parts = line.split("\t")
            if len(parts) >= 6 and parts[0] == look_id:
                zh = parts[5]
        name = "GX9卡-LUT-%s" % label
        cfg = CFG.encode("utf-8")
        ck(len(cfg) <= 512, "CFG is <= 512 B", len(cfg))
        meta = dict(meta, zh=zh)
        docs = card_doc(look_id, label, lutbin, meta).encode("utf-8")
        target = desktop / name
        if target.exists() and not a.force:
            ck(False, "card dir does not exist yet (use --force to replace)", str(target))
            continue

        tmp = LUTS / "build" / "_cfg_check.txt"
        tmp.write_bytes(cfg)
        r = subprocess.run([sys.executable, str(CHECKER), str(tmp), "--profile", "lut"],
                           capture_output=True, text=True,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        ck(r.returncode == 0, "check_cfg_navv28.py --profile lut: PASS",
           [ln for ln in r.stdout.splitlines() if ln.strip()][-1] if r.stdout else "")
        tmp.unlink()
        if not a.no_unicorn:
            ck(unicorn_check(blob, cfg, lutbin, look_id, c2n) is not False,
               "unicorn card check for %s" % look_id)
            if not strength_done:
                ck(strength_check(blob, cfg, lutbin, look_id, c2n) is not False,
                   "LUTSTR 0..4 works on the card table")
                strength_done = True

        target.mkdir(parents=True, exist_ok=True)
        (target / "GX9LDR.BIN").write_bytes(blob)
        (target / "NOVAHOLD.CFG").write_bytes(cfg)
        (target / "NOVALUT.BIN").write_bytes(lutbin)
        (target / "NOVALANG.BIN").write_bytes(lang)
        (target / "怎么做.txt").write_bytes(docs)
        say("  card: %s" % target)
        manifest.append("## %s  (%s)" % (name, look_id))
        for f in CARD_FILES:
            fp = target / f
            h = sha(fp)
            say("    %-12s %8d B  %s" % (f, fp.stat().st_size, h))
            manifest.append("  %-12s %8d B  %s" % (f, fp.stat().st_size, h))
        manifest.append("")
        # the five files must be exactly the five expected ones
        extra = sorted(x.name for x in target.iterdir())
        ck(extra == sorted(CARD_FILES), "the card holds exactly the five expected files", extra)

    (LUTS / "cards-manifest.txt").write_text("\n".join(manifest) + "\n", encoding="utf-8")
    say("\nmk_lut_cards: %d checks, %d failed  (manifest -> out/luts/cards-manifest.txt)"
        % (len(PASS) + len(FAIL), len(FAIL)))
    if FAIL:
        for f in FAIL:
            say("  - " + f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
