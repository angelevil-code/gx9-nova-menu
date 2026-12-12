#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mk_cards_navv41.py -- build the one delivery card: GX9卡-navv41-胶卷

    python port/gx9/navv41/mk_cards_navv41.py [--force] [--desktop DIR]

WHAT IS ON THE CARD (a:\\, 8.3 names, no subdirectories -- PAYLOAD-RULES 6)
    GX9LDR.BIN     out/GX9LDR_NAVV41.BIN, sealed, byte-identical to the released payload
    NOVAHOLD.CFG   AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 AWAYDOT=1 AWAYLOG=0 AUTOBACK=1 LUTPRE=1
                   OSDMENU=1 + the measured key masks (all three deliveries' switches, together)
    NOVAUI.CFG     LUTSTR=4 LUTSEL=4 -- the boot look is 青橙 (teal-orange = slot 4) and the grid
                   opens with that cell highlighted
    NOVALANG.BIN   out/NOVALANG_NAVV41.BIN: navv8's 86-string Chinese catalogue + the twelve film
                   names + 胶片/移动/应用/返回 + the four toasts (80 736 B, pinned sha256)
    NOVALUT.BIN    青橙 (teal-orange), byte-identical to NOVALU4.BIN: the table an AWAY flight arms
                   at boot
    NOVALU0..11.BIN  the twelve film tables the picker switches between (2948 B each)
    NOVALU.TXT     the twelve Chinese names, one per line (the payload also bakes them; this file is
                   what makes the card self-documenting and overridable)
    怎么做.txt      how to fly it and what to look for

VERIFIED BEFORE A CARD IS WRITTEN
    * the payload is the sealed navv41 (kit/payload_seal.py verify + the exact length/sha of the
      build that produced it is not baked in: the seal is verified cryptographically and the file is
      compared with out/GX9LDR_NAVV41.BIN, so a stale copy cannot be shipped);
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
PAYLOAD = OUT / "GX9LDR_NAVV41.BIN"
PACK = OUT / "NOVALANG_NAVV41.BIN"
PACK_SHA = "a5ff11ba41f243e5b42e469b08307cd1de6cc66944a511f80f38c29b9af3aae5"
DEFAULT_LOOK = "teal-orange"
DEFAULT_SLOT = 4
CARD_NAME = "GX9卡-navv41-胶卷"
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

CFG = """# navv41 film card: non-default keys only (0 = off, 1 = on).
AWAY=1
LUTHOOK=1
LUTARM=1
LUTSTR=4
LUTPRE=1
FRAMES=6000
HOLD=1800000
HOLDMAX=1800000
REAL=0
P9REAL=0
AWAYLOG=0
AWAYDOT=1
# page arrows default to 0 (never measured) and BACK to 0x80; this body sends 0x480.
KEY_BACK=0x480
KEY_PREV=0x40
KEY_NEXT=0x20
"""

UI_CFG = """# navv41 film picker state -- read when the Film page opens AND at boot (the boot look);
# SET rewrites these two keys, every other byte of this file is preserved.
LUTSTR=4
LUTSEL=4
"""

HOWTO = """════ GX9卡-navv41-胶卷（navv40 胶卷 + LUT 点不亮的根因修复）════
  本卡：Fn2 进菜单 → 第 6 页 "Film" → 12 个胶卷筒；方向键选，SET 真的换 look（换完仍留在这页），
        Fn2 回取景。菜单占屏时相机自己的 OSD（对焦框等）被关掉，回取景自动恢复。
  载荷：navv41（{plen} B，sha256 {psha}），AWAY=1 直通：LUT 生效但不占屏。
  CFG：AWAY=1 LUTHOOK=1 LUTARM=1 LUTSTR=4 LUTPRE=1 HOLD=1800000 HOLDMAX=1800000
       OSDMENU=1 AUTOBACK=1 KEYPOLL=5（关键键排在最前面）
  NOVAUI.CFG：LUTSTR=4 LUTSEL={slot}（青橙 = NOVALU{slot}.BIN，开机就高亮那一格）
  NOVALUT.BIN：青橙（默认取景 look，和 NOVALU{slot}.BIN 逐字节相同）
  NOVALU0..11.BIN：12 条胶片表（每条 2,948 B），SET 时读对应那张送进 LUT section

【这一版修的是什么（navv40 真机日志的结论）】
  navv40 的日志里有 luthook=1 lutcard=1 lutf=926，却 apbl=0 —— 继电器跑了 926 次，
  一个字节都没写进 section，画面当然不变色。原因不是 LUT 代码坏了，是 CFG 没读完：
  NOVAHOLD.CFG 有 616 B，而旧版只读 511 B，于是最后 12 个键（AWAY=1、LUTPRE=1、OSDMENU=1、
  AUTOBACK=1、KEYPOLL=5、SAFE=1、IDGATE=1 …）全部被静默丢掉，飞机按 AWAY=0 跑 —— 而
  "开机把表写进 section"只在 AWAY=1 时发生。日志里的 cfg=30 就是这 30 个键。
  这一版的修法：
  1) 读 CFG 的缓冲从 512 B 提到 2048 B；万一还有超长文件，日志会打印 cfgtrunc=1，不再静默。
  2) 开机点亮不再只靠 AWAY：只要 LUTHOOK=1 且钩子装上了，就一定把 ON 写下去 ——
     依次尝试 NOVAUI.CFG 的 LUTSEL=n → NOVALU<n>.BIN、卡上的 NOVALUT.BIN、最后是恒等表
     （恒等表不改颜色，但 section 确实被写，日志 apbl>0），用的哪一张记在 awaylutsrc=2/1/0。
  3) 卡上另写 LUTARM=1：即使 AWAY 又被丢掉，LUT 也会开机点亮（双保险）。
  4) "挂一会儿自动被踢回固件页"：旧上限 MAX_HOLD_MS=60 s，且 HOLDMAX= 会被 HOLD 前缀吃掉。
     现在 HOLDMAX=（默认 1800000 ms = 30 分钟）就是 HOLD= 的上限，解析顺序也修了；
     AWAY=1 的飞行本来就没有 FRAMES/HOLD 预算，菜单会一直挂着，只有你自己退出。
  5) 断言补了"活性"一类：用这张真卡跑一趟，必须 apbl>0、luton=1，且 section 里那 729 个节点
     逐字节等于所选 NOVALU<n>.BIN。navv40 的 915 条断言没有一条问过这个，所以全绿也漏了。

【12 条胶片（格子顺序 = NOVALU 编号）】
{names}

【插卡后怎么验】（5 步）
  1) 关机 → 插本卡 → 开机，等约 3 秒：取景应是青橙（暗部青、高光橙）。
     想确认"真的写进去了"：看卡上日志 NOVAHOLD.LOG，应有 luton=1 且 apbl>0、awaylutsrc=2。
  2) 点一下 Fn2 进菜单。左/右翻页到第 6 页（页头 "7/9"，标题 FILM）——应看到 4×3 共 12 个胶卷筒：
     筒身是每条 look 自己的中间调，标签带上是它的肤色/天空/植被三个色块，当前格是 2px 琥珀框。
     这一页上相机自己的对焦框/箭头应该看不见了（被 OSDMENU=1 关掉）。
  3) 方向键移动：←→ 走一格，↑↓ 跨一行（到边界会绕回）。移到别的格子按 SET：
     取景里的颜色立刻变成那一条 look，底部提示"已应用"，而菜单仍然在（再按 SET 可继续换）。
  4) 点一下 Fn2 回取景：保持刚选的那条 look，相机自己的对焦框/箭头也回来了。
     关机再开，格子仍停在那一条（NOVAUI.CFG 的 LUTSEL）。
  5) 让它挂着：菜单开着不管它，应当一直开着（AWAY=1 没有时间预算）。要退出只有两种：
     按住 Fn2 约 2 秒（或 SET 在 Exit NOVA 行）—— 那是"卸载"，卸载后本次开机就不会再进菜单了，
     要重新插卡/重新开机（这一点写清楚，免得以为"Fn2 坏了"）。

【日志怎么看】（卡根，最多四份，名字见下面）
  verdict=HOOKED / away=1 awaystate=pass / luthook=1 luton=1 lutw=4 / apbl>0 = section 真被写了
  awaylutsrc=2 = 用的是 NOVAUI.CFG 指的 NOVALU<n>.BIN；1 = NOVALUT.BIN；0 = 恒等表（没找到表）
  cfg= ~44 / cfgtrunc=1（若出现：CFG 超出缓冲，尾部没读到 —— 请把文件缩短后重试）
  holdms=1800000 holdmax=1800000 = 菜单预算（AWAY=1 时这张卡不受它约束）
  boot#N t_entry=<ms> 开头 = 这是第 N 次开机、进入时刻
  cfgretry= / lutretry= 非 0 = 第一次读卡没成，重试了几次（0/不打印 = 一次就读到）
  lutpre=1 = settle 之前先写过一次表；osdmenu=1 = 菜单级 OSD 抑制已装
  osdon=1 osdsw=1 = 菜单正占屏、相机 OSD 已关；osdsw=2 且 osdon=0 = 已恢复
  awaywdc= 非 0 = 有一次是看门狗替你把菜单关掉的（相机停交换时）
  lutstr=4 lutstrp=100 = 100% 强度（胶片选择器总是整条表，不混）

【注意】
  · 真机还没有跑过这一版；上面的"应看到"是离线（unicorn + 逐字节）验证的预期，不是实测。
  · 换 look 需要卡上有 NOVALU<n>.BIN；缺了那一条只会在底部提示"没有胶片表"，画面和 CFG 都不动。
  · 名字来自 NOVALU.TXT（可改）；载荷里另烘了一份同样的中文名，删掉 NOVALU.TXT 也不会空白。
  · 菜单级 OSD 抑制若在你机身上被拒（日志 osdms=0x3x、osdmenu=0），画面就是 navv39 的样子，
    其他功能（胶卷、日志轮转、退出）不受影响。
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
    print("mk_cards_navv41.py: building %s" % CARD_NAME)

    ck(PAYLOAD.exists(), "out/GX9LDR_NAVV41.BIN exists")
    payload = PAYLOAD.read_bytes()
    ck((HERE / "out" / "navv41.sealed.bin").exists() and
       payload == (HERE / "out" / "navv41.sealed.bin").read_bytes(),
       "the delivery BIN is the build's own sealed image")
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(PAYLOAD), "--expect-fw", "0x0151", "--expect-abi", "1"],
                       capture_output=True, text=True)
    ck(r.returncode == 0, "the payload's GX9S trailer verifies (fw 0x0151 / abi 1)",
       (r.stdout + r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr) else "")

    ck(PACK.exists(), "out/NOVALANG_NAVV41.BIN exists")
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

    # navv41: the two CFG files are ALSO kept in the delivery directory (tiny, text only) so the
    # build's liveness suite boots the REAL card without depending on the desktop copy.
    conf = HERE / "cardconf"
    conf.mkdir(exist_ok=True)
    (conf / "NOVAHOLD.CFG").write_bytes(CFG.encode())
    (conf / "NOVAUI.CFG").write_bytes(UI_CFG.encode())
    ck(len(CFG.encode()) < 400, "NOVAHOLD.CFG is under 400 B: 4x margin against the 2048 B buffer "
       "and 2.5x against the 1023 B card policy", "%d B" % len(CFG.encode()))
    ck(len(CFG.encode()) < 1023, "NOVAHOLD.CFG is inside check_card_cfg.py's 1023 B card policy")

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
    for want in ("AWAY=1", "LUTHOOK=1", "LUTARM=1", "LUTSTR=4", "LUTPRE=1", "HOLD=1800000",
                 "HOLDMAX=1800000", "AWAYDOT=1", "AWAYLOG=0", "REAL=0", "P9REAL=0",
                 "FRAMES=6000", "KEY_BACK=0x480", "KEY_PREV=0x40", "KEY_NEXT=0x20"):
        ck(want in cfg_lines, "NOVAHOLD.CFG asks for %s" % want)
    ck("OSDOFF=1" not in cfg_lines,
       "the card does NOT arm the whole-flight OSD kill (that would fight OSDMENU=1)")
    print("\n  card: %s" % card)
    for f in files:
        p = card / f
        print("    %-16s %7d B  %s" % (f, p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest()[:16]))
    print("\nPASS -- the delivery card is written and every file verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
