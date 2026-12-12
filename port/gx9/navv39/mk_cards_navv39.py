#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mk_cards_navv39.py -- build the one delivery card: GX9卡-navv39-胶卷

    python port/gx9/navv39/mk_cards_navv39.py [--force] [--desktop DIR]

WHAT IS ON THE CARD (a:\\, 8.3 names, no subdirectories -- PAYLOAD-RULES 6)
    GX9LDR.BIN     out/GX9LDR_NAVV39.BIN, sealed, byte-identical to the released payload
    NOVAHOLD.CFG   AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 + the measured key masks (the pass-through
                   card the LUT already flies on, now with the film page)
    NOVAUI.CFG     LUTSTR=4 LUTSEL=4 -- the boot look is 青橙 (teal-orange = slot 4) and the grid
                   opens with that cell highlighted
    NOVALANG.BIN   out/NOVALANG_NAVV39.BIN: navv8's 86-string Chinese catalogue + the twelve film
                   names + 胶片/移动/应用/返回 + the four toasts (80 736 B, pinned sha256)
    NOVALUT.BIN    青橙 (teal-orange), byte-identical to NOVALU4.BIN: the table an AWAY flight arms
                   at boot
    NOVALU0..11.BIN  the twelve film tables the picker switches between (2948 B each)
    NOVALU.TXT     the twelve Chinese names, one per line (the payload also bakes them; this file is
                   what makes the card self-documenting and overridable)
    怎么做.txt      how to fly it and what to look for

VERIFIED BEFORE A CARD IS WRITTEN
    * the payload is the sealed navv39 (kit/payload_seal.py verify + the exact length/sha of the
      build that produced it is not baked in: the seal is verified cryptographically and the file is
      compared with out/GX9LDR_NAVV39.BIN, so a stale copy cannot be shipped);
    * every NOVALU<n>.BIN passes the payload's own format checks (magic/version/header/nodes/mode/
      flags/crc32/ranges);
    * NOVALUT.BIN == NOVALU4.BIN byte for byte (the boot look IS the highlighted look);
    * NOVAUI.CFG's LUTSEL is one of the twelve and points at 青橙;
    * the names file has exactly twelve lines and every name is <= 23 UTF-8 bytes;
    * the language pack has the pinned sha256 and carries every CJK glyph of the twelve names;
    * the card directory holds ONLY 8.3 names, no subdirectory.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "out"
LUTS = OUT / "luts"
PAYLOAD = OUT / "GX9LDR_NAVV39.BIN"
PACK = OUT / "NOVALANG_NAVV39.BIN"
PACK_SHA = "a5ff11ba41f243e5b42e469b08307cd1de6cc66944a511f80f38c29b9af3aae5"
DEFAULT_LOOK = "teal-orange"
DEFAULT_SLOT = 4
CARD_NAME = "GX9卡-navv39-胶卷"
LUT_SHA = b"NVLUTBIN"

# keep in step with tools/mk_swatches.py's LOOKS order (= CARD row order = NOVALU<n> number)
LOOKS = (
    ("portra-400", "波特拉 400"),
    ("portra-160", "波特拉 160"),
    ("ektar-100", "埃克塔 100"),
    ("velvia-50", "维尔维亚 50"),
    ("teal-orange", "青橙"),
    ("classic-chrome", "经典铬"),
    ("kodak-2383", "柯达 2383"),
    ("eterna", "埃特纳"),
    ("gold-200", "柯达金 200"),
    ("pro-400h", "富士 400H"),
    ("acros-100", "阿科斯 100"),
    ("mono-soft", "柔和黑白"),
)

CFG = """# navv39 film card: AWAY=1 pass-through + the LUT engine + the film picker (Fn2 -> page 6)
# (unspelled keys keep the payload default)
HOOK=1
PROBE=0
FRAMES=6000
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
AWAYDB=0
AWAYBOTH=1
AWAYLOG=1
AWAYDOT=1
KEYPOLL=5
"""

UI_CFG = """# navv39 film picker state -- read when the Film page opens; SET rewrites these two keys.
LUTSTR=4
LUTSEL=4
"""

HOWTO = """════ GX9卡-navv39-胶卷（navv39 + 12 条胶片表）════
  本卡：Fn2 进菜单 → 翻到第 6 页 "Film" → 12 个胶卷筒；方向键选，SET 真的换 look，Fn2 回取景。
  载荷：navv39（{plen} B，sha256 {psha}），AWAY=1 直通：LUT 生效但不占屏；
        Fn2 点一下进菜单、再点一下回取景、按住 2 秒退出。
  CFG：AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 AWAYDOT=1 REAL=0 AWAYBOTH=1 AWAYLOG=1
  NOVAUI.CFG：LUTSTR=4 LUTSEL={slot}（青橙 = NOVALU{slot}.BIN，开机就高亮那一格）
  NOVALUT.BIN：青橙（默认取景 look，和 NOVALU{slot}.BIN 逐字节相同）
  NOVALU0..11.BIN：12 条胶片表（每条 2,948 B），SET 时读对应那张送进 LUT section

【12 条胶片（格子顺序 = NOVALU 编号）】
{names}

【插卡后怎么验】（4 步）
  1) 关机 → 插本卡 → 开机，等约 3 秒：取景应是青橙（暗部青、高光橙）。
  2) 点一下 Fn2 进菜单。左/右翻页到第 6 页（页头 "7/9"，标题 FILM）——应看到 4×3 共 12 个胶卷筒：
     筒身是每条 look 自己的中间调，标签带上是它的肤色/天空/植被三个色块，当前格是 2px 琥珀框。
  3) 方向键移动：←→ 走一格，↑↓ 跨一行（到边界会绕回）。移到别的格子按 SET：
     取景里的颜色应立刻变成那一条 look，格子的琥珀框跟着走，屏幕底部提示 "已应用"。
  4) 点一下 Fn2 回取景：应保持刚选的那条 look。关机再开，格子仍停在那一条（NOVAUI.CFG 的 LUTSEL）。

【日志怎么看】（卡根 a:\\NOVAHOLD.LOG）
  verdict=HOOKED / away=1 awaystate=pass / luthook=1 luton=1 lutw=4
  lutflags=0x07 lutmode=7 = 完整 Y+Cb+Cr，不是固件的 chroma-only 0x05
  lutstr=4 lutstrp=100 = 100% 强度（胶片选择器总是整条表，不混）
  awaytap / awayseen / awayfn2 在你按 Fn2 后增长 = 按键真的被看到
  lutnonce 非 0、lutshadowok=1 = 本趟签名与影子不同，门闸放行

【注意】
  · 真机还没有跑过这一版；上面的"应看到"是离线（unicorn + 逐字节）验证的预期，不是实测。
  · 换 look 需要卡上有 NOVALU<n>.BIN；缺了那一条只会在底部提示"没有胶片表"，画面和 CFG 都不动。
  · 名字来自 NOVALU.TXT（可改）；载荷里另烘了一份同样的中文名，删掉 NOVALU.TXT 也不会空白。
"""


def ck(ok, what, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    if not ok:
        raise SystemExit("card build refused: " + what)


def valid_lut(data: bytes) -> bool:
    if len(data) != 2948 or data[:8] != LUT_SHA:
        return False
    version, hsz, nodes, mode, flags, serial, crc = struct.unpack_from("<HHIIIII", data, 8)
    if (version, hsz, nodes, mode, flags) != (1, 32, 729, 7, 7):
        return False
    if crc != zlib.crc32(data[32:]) & 0xFFFFFFFF:
        return False
    for n in range(729):
        y, bc = struct.unpack_from("<HH", data, 32 + 4 * n)
        if y > 63 or bc > 4095:
            return False
    return True


def is_83(name: str) -> bool:
    stem, dot, ext = name.rpartition(".")
    if not dot or len(ext) != 3:
        return False
    return 1 <= len(stem) <= 8 and all(c.isalnum() or c in "_-" for c in stem) and ext.isalnum()


def cjk_missing(pack: Path, names) -> str:
    d = pack.read_bytes()
    off, size = struct.unpack_from("<II", d, 12)
    A = d[off:off + size]
    ns, np_, sb = struct.unpack_from("<III", A, 4)
    q = 16 + ns * 8 + ((sb + 3) & ~3)
    fonts = ["F_XS", "F_SM", "F_MD", "F_MDB", "F_LG", "F_ROW", "F_XL", "F_S9L"]
    cov = {}
    for i in range(np_):
        n, blob = struct.unpack_from("<II", A, q)
        q += 8
        if n:
            cov[fonts[i]] = set(struct.unpack_from("<%dH" % n, A, q))
            q += (n * 2 + 3) & ~3
            q += n * 12
            q += (blob + 3) & ~3
        else:
            cov[fonts[i]] = set()
    miss = sorted({c for nm in names for c in nm if not c.isascii() and c != " " and
                   ord(c) not in cov["F_XS"]})
    return "".join(miss)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--desktop", default=str(Path.home() / "Desktop"))
    a = ap.parse_args()
    print("mk_cards_navv39.py: building %s" % CARD_NAME)

    ck(PAYLOAD.exists(), "out/GX9LDR_NAVV39.BIN exists")
    payload = PAYLOAD.read_bytes()
    ck((HERE / "out" / "navv39.sealed.bin").exists() and
       payload == (HERE / "out" / "navv39.sealed.bin").read_bytes(),
       "the delivery BIN is the build's own sealed image")
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(PAYLOAD), "--expect-fw", "0x0151", "--expect-abi", "1"],
                       capture_output=True, text=True)
    ck(r.returncode == 0, "the payload's GX9S trailer verifies (fw 0x0151 / abi 1)",
       (r.stdout + r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr) else "")

    ck(PACK.exists(), "out/NOVALANG_NAVV39.BIN exists")
    pack = PACK.read_bytes()
    ck(hashlib.sha256(pack).hexdigest() == PACK_SHA, "the language pack is the pinned one")
    names = [cn for _i, cn in LOOKS]
    ck(not cjk_missing(PACK, names), "the pack carries every CJK glyph of the twelve names")

    tables = {}
    for i, (look, _cn) in enumerate(LOOKS):
        p = LUTS / look / "NOVALUT.BIN"
        ck(p.exists(), "look %d table exists: %s" % (i, look))
        data = p.read_bytes()
        ck(valid_lut(data), "look %d (%s) passes the payload's own NOVALUT format checks" % (i, look))
        tables["NOVALU%d.BIN" % i] = data
    ck(tables["NOVALU4.BIN"] == (LUTS / DEFAULT_LOOK / "NOVALUT.BIN").read_bytes(),
       "NOVALU4.BIN is teal-orange (the boot look)")
    ck(len({hashlib.sha256(v).hexdigest() for v in tables.values()}) == 12, "the twelve tables are distinct")

    ck(len(names) == 12 and all("\n" not in n for n in names), "twelve one-line names")
    ck(all(len(n.encode("utf-8")) <= 23 for n in names), "every name is <= 23 UTF-8 bytes")
    ck(all(is_83(k) for k in tables) and is_83("NOVALUT.BIN") and is_83("NOVALANG.BIN") and
       is_83("NOVAUI.CFG") and is_83("NOVAHOLD.CFG") and is_83("NOVALU.TXT") and is_83("GX9LDR.BIN"),
       "every card file name is 8.3")

    card = Path(a.desktop) / CARD_NAME
    if card.exists():
        if not a.force:
            raise SystemExit("%s exists -- pass --force to replace it" % card)
        shutil.rmtree(card)
    card.mkdir(parents=True)
    (card / "GX9LDR.BIN").write_bytes(payload)
    (card / "NOVAHOLD.CFG").write_bytes(CFG.encode())
    (card / "NOVAUI.CFG").write_bytes(UI_CFG.encode())
    (card / "NOVALANG.BIN").write_bytes(pack)
    (card / "NOVALUT.BIN").write_bytes(tables["NOVALU4.BIN"])
    for k, v in tables.items():
        (card / k).write_bytes(v)
    (card / "NOVALU.TXT").write_bytes(("\n".join(names) + "\n").encode("utf-8"))
    howto = HOWTO.format(plen=len(payload), psha=hashlib.sha256(payload).hexdigest(), slot=DEFAULT_SLOT,
                         names="\n".join("  %2d  %-12s %s" % (i, n, "NOVALU%d.BIN" % i)
                                         for i, n in enumerate(names)))
    (card / "怎么做.txt").write_bytes(howto.encode("utf-8"))

    files = sorted(p.name for p in card.iterdir())
    ck(all(is_83(f) or f == "怎么做.txt" for f in files), "every file on the card is 8.3 (or the readme)")
    ck(not any(p.is_dir() for p in card.iterdir()), "the card has no subdirectories")
    ck(len(files) == 19, "19 files: payload + 2 cfg + pack + 12 tables + NOVALUT + NOVALU.TXT + readme",
       str(len(files)))
    ck((card / "NOVAUI.CFG").read_text().count("LUTSEL=4") == 1, "NOVAUI.CFG pins LUTSEL=4")
    cfg_lines = [ln.strip() for ln in (card / "NOVAHOLD.CFG").read_text().splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
    ck("AWAY=1" in cfg_lines and "LUTHOOK=1" in cfg_lines and "KEYPOLL=5" in cfg_lines,
       "NOVAHOLD.CFG asks for AWAY=1 / LUTHOOK=1 / KEYPOLL=5")
    print("\n  card: %s" % card)
    for f in files:
        p = card / f
        print("    %-16s %7d B  %s" % (f, p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest()[:16]))
    print("\nPASS -- the delivery card is written and every file verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
