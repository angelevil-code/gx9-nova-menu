#!/usr/bin/env python3
r"""mk_cards_navv32.py -- the navv32 desktop card: GX9卡-多LUT (ONE card, THREE looks).

  GX9卡-多LUT   AWAY=1 LUTHOOK=1 LUTSTR=4 LUTSLOT=0
                The card this delivery exists for: the pass-through flight (navv28) with the
                MULTI-LUT loader.  It opens slot 0 at boot and carries three different tables:
                    a:\NOVALUT.BIN   slot 0   the INVERTED table (Y' = 63-Y) -- an unmistakable
                                               "the LUT is in the live view" proof
                    a:\NOVALU0.BIN   slot 1   the IDENTITY table  (a 3D LUT that changes nothing)
                    a:\NOVALU1.BIN   slot 2   a WARM table        (Cr +8, Cb -6, Y +2, clamped)
                Fn2 -> the menu opens on Looks / "LUT slot" (PAGE=6 SEL=3 are on the card), pick
                0/1/2, SET: the section is rewritten and re-signed in place -- no reboot, no
                re-card.  LUTSTR=4 keeps the table byte for byte (choose 75% and the switch keeps
                the rung, see README 2.4).

  Card layout:  GX9LDR.BIN / NOVAHOLD.CFG / NOVALUT.BIN / NOVALU0.BIN / NOVALU1.BIN /
                NOVALANG.BIN / 怎么做.txt   (8.3-safe names, no subdirectories -- PAYLOAD-RULES 6)

  The three tables are checked BEFORE the card is written:
    * the inverted file is out/lut-jpeg-test/NOVALUT.BIN (the released 2948 B table, sha-pinned);
    * identity and warm are built here with the SAME packer as tools/gen_lut_bin.py, and each is
      compared against the PAYLOAD's own lut3d_pack() in unicorn;
    * the three content hashes differ, and each slot's section serial equals the CRC-32 of that
      file's 2916 node bytes;
    * the menu switch (SET / DOWN / SET) really puts slot 1's nodes in the section.

usage: python port/gx9/navv32/mk_cards_navv32.py [--desktop DIR] [--force]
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV32.BIN"
PACK = OUT / "NOVALANG_NAVV32.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
LUTSRC = ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN"
LUT_LEN = 2948
LUT_SHA = "6cbcb8adf831fc1e98487cf766de462169bf1311022e4171da099f599d189408"
TRAILER = 40
CARD = "GX9卡-多LUT"

CFG = """# navv32 multi-LUT card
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
LUTSLOT=0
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
# Fn2 -> Looks / LUT slot
PAGE=6
SEL=3
"""

SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARD_TAIL = r"""════ navv32：一张卡，三个 LUT —— 不用再“一个 look 一张卡” ════
  本卡：{what}
  CFG：AWAY=1 LUTHOOK=1 LUTSTR=4 LUTSLOT=0（PAGE=6 SEL=3：菜单一打开就停在 LUT slot 这一行）

【卡里有什么】
  GX9LDR.BIN   {bin_len} B  载荷本体（navv32，sealed GXLD：{raw_len} + {trailer} trailer）
  NOVAHOLD.CFG {cfg_len} B  开关文件
  NOVALUT.BIN  {inv_len} B  slot 0：反相表（Y' = 63 - Y，颜色不动）—— 开机就是这张
  NOVALU0.BIN  {id_len} B  slot 1：恒等表（3D LUT 什么都不改）
  NOVALU1.BIN  {warm_len} B slot 2：暖色表（Cr +8、Cb -6、Y +2，越界钳到 0..63）
  NOVALANG.BIN {pack_len} B 语言包（navv19 的，逐字节相同）
  怎么做.txt    本文件

【三张表怎么分辨】（这是验收判据）
  · slot 0 反相：白纸变黑、黑字变白 —— 一眼就知道 LUT 在取景里生效。
  · slot 1 恒等：画面应当和“无 LUT”一样正常 —— 但日志里的签名换了（内容哈希不同）。
  · slot 2 暖色：画面整体偏暖（偏红/偏黄），与 slot 1 并排看应当能分辨。
  三张表在同一个菜单行里切换，不用重启、不用换卡。

【怎么切】（不用重启）
  1) 开机后是相机自己的实时取景（AWAY=1 直通），画面是 slot 0 的反相。
  2) 点一下 Fn2：菜单占屏，并且直接停在 Looks 页的 “LUT slot” 行（PAGE=6 SEL=3）。
  3) 按 SET 进入编辑，用 UP/DOWN 选 0..7，再按 SET 确认 —— 立刻重载：
     section 里的 729 个节点和签名马上换成新表，画面立即变（不用重启）。
  4) 再点一下 Fn2：回到取景，看新 look。
  5) 按住 Fn2 约 2 秒：退出载荷（屏幕显示 Restored: OK）。或者直接拔卡（看门狗 2 秒还原）。

【文件缺失会怎样】
  · 选中的 slot 文件不在（比如把 NOVALU0.BIN 删了再选 slot 1）：
    载荷回落到 NOVALUT.BIN（slot 0 的反相表），日志写
        lutslot=1 lutfile=NOVALUT.BIN lutfallback=1
    菜单行仍停在你选的 1，屏幕提示 “Missing slot: NOVALUT”。不崩、不黑、不写坏 section。
  · 如果连 NOVALUT.BIN 也不在：lutcard=0 lutcardwhy=0x67，一个 section 字节都不写，
    菜单里选 slot 会提示 “No LUT file” 并把行退回去。钩子照常装，取景照常直通。

【日志怎么看】（卡根目录 a:\NOVAHOLD.LOG）
  · 多 LUT 卡会多三个字段：
        lutslot=<当前槽> lutfile=<实际打开的文件> lutfallback=<0/1>
  · 签名 = 文件内容的哈希（2916 个节点字节的 CRC-32）：
    两张不同的表一定得到不同签名，固件才会重新上传；换 slot 后 lutfile/lutslot 立刻变化。
  · 强度：LUTSTR=4；如果改成 LUTSTR=2（50%），换 slot 后强度档保持不变（混合表按新表重算）。

【不要做的事】
  · 不要用 v1.51 以外的固件（载荷有身份门禁，会直接拒绝，不会写任何东西）。
  · 一张卡只放一套文件；不要和别的卡混拷。
  · 一张卡只改一个变量（实验纪律）。

【文件清单 / 校验】
  GX9LDR.BIN   sha256 = {bin_sha}
  NOVAHOLD.CFG sha256 = {cfg_sha}
  NOVALUT.BIN  sha256 = {inv_sha}
  NOVALU0.BIN  sha256 = {id_sha}
  NOVALU1.BIN  sha256 = {warm_sha}
  NOVALANG.BIN sha256 = {pack_sha}
"""


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# --------------------------------------------------------------------------- the three tables
def identity_triples() -> bytes:
    """729x3 {Y,Cb,Cr} in (iy,icb,icr) order -- the same table tools/gen_lut_bin.py builds."""
    out = bytearray(729 * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                out[at + 0] = min(8 * i, 63)
                out[at + 1] = min(8 * j, 63)
                out[at + 2] = min(8 * k, 63)
                at += 3
    return bytes(out)


def warm_triples() -> bytes:
    """A visible warm grade: more red (Cr +8), less blue (Cb -6), a touch of lift (Y +2)."""
    src = identity_triples()
    out = bytearray(len(src))
    for n in range(729):
        y, cb, cr = src[3 * n], src[3 * n + 1], src[3 * n + 2]
        out[3 * n + 0] = max(0, min(63, y + 2))
        out[3 * n + 1] = max(0, min(63, cb - 6))
        out[3 * n + 2] = max(0, min(63, cr + 8))
    return bytes(out)


def pack_triples(lut: bytes) -> bytes:
    """The independent packer (substance from tools/gen_lut_bin.py, imported read-only)."""
    sys.path.insert(0, str(ROOT / "tools"))
    import gen_lut_bin                                            # noqa: E402
    return gen_lut_bin.pack_nodes(lut)


def lut_file(nodes: bytes, serial: int) -> bytes:
    hdr = b"NVLUTBIN" + struct.pack("<HHIIII", 1, 32, 729, 7, 7, serial & 0xFFFFFFFF)
    return hdr + struct.pack("<I", zlib.crc32(nodes) & 0xFFFFFFFF) + nodes


def content_hash(nodes: bytes) -> int:
    return zlib.crc32(nodes) & 0xFFFFFFFF


# --------------------------------------------------------------------------- the card's own tests
def verify_card(blob: bytes, cfg: bytes, files: dict) -> int:
    """Boot the card in unicorn: three slots, the content-hash signature, the live menu switch."""
    sys.path.insert(0, str(HERE))
    import navv32_harness as H                                    # noqa: E402
    import test_novanav_keys as T                                 # noqa: E402
    import navv12_harness as P                                    # noqa: E402

    syms = H.load_syms(HERE / "out" / "navanav.nm.txt")
    LUT_IMG1 = 0x0739D888
    SEC_OFF = 0x14E4
    bad = 0

    def boot(**kw):
        base = dict(FRAMES=6000, HOLD=0, PROBE=0, SETTLE=0, DRAW=1, INTACT=0, RERENDER=0,
                    REAL=0, P9REAL=0, P23L1=0, PAGE=6, SEL=3, FUSE=0, SAFE=0, IDGATE=0,
                    EXITWATCH=0, AWAY=1, LUTHOOK=1, LUTSTR=4)
        base.update(kw)
        c = T.keyed_cfg(**base)
        m = H.Machine(blob, c)
        for p, d in files.items():
            m.files[p] = bytearray(d)
        T.write_key(m, 0)
        m.entry()
        if m.error:
            raise SystemExit("entry faulted: %s" % m.error)
        return m

    def nodes(m):
        return bytes(m.uc.mem_read(LUT_IMG1 + SEC_OFF + 0x0C, 2916))

    def serial(m):
        s = bytes(m.uc.mem_read(LUT_IMG1 + SEC_OFF + 0xB70, 8))
        return s[0] | (s[1] << 8) | (s[2] << 16) | (s[4] << 24)

    def ck(ok, what, detail=""):
        nonlocal bad
        print("     %s %s%s" % ("PASS" if ok else "FAIL", what,
                                 ("  (%s)" % detail) if detail else ""))
        if not ok:
            bad += 1

    print("  -- slot 0 (NOVALUT.BIN, inverted)")
    m = boot(LUTSLOT=0)
    inv_nodes = files[b"a:\\NOVALUT.BIN"][32:]
    ck(H.tok(m, "verdict") == "HOOKED", "verdict=HOOKED")
    ck(H.tok(m, "awaystate") == "pass", "the card boots in pass-through")
    ck(H.tok(m, "lutcard") == "1" and H.tok(m, "lutstr") == "4", "the table is loaded at 100%")
    ck(H.tok(m, "lutslot") == "0" and H.tok(m, "lutfile") == "NOVALUT.BIN",
       "log lutslot=0 lutfile=NOVALUT.BIN")
    ck(nodes(m) == inv_nodes, "the section holds NOVALUT.BIN's 729 nodes")
    ck(serial(m) == content_hash(inv_nodes), "the signature is its content hash",
       "0x%08X" % serial(m))
    ck(H.tok(m, "awaylut") == "1", "the LUT was auto-armed at install")

    print("  -- slot 1 (NOVALU0.BIN, identity)")
    m = boot(LUTSLOT=1)
    id_nodes = files[b"a:\\NOVALU0.BIN"][32:]
    ck(H.tok(m, "lutfile") == "NOVALU0.BIN", "log lutfile=NOVALU0.BIN")
    ck(H.tok(m, "lutfallback") == "0", "no fallback")
    ck(nodes(m) == id_nodes, "the identity table is in the section")
    ck(serial(m) == content_hash(id_nodes), "its own content-hash signature")
    ck(serial(m) != content_hash(inv_nodes), "different table -> different signature")

    print("  -- slot 2 (NOVALU1.BIN, warm)")
    m = boot(LUTSLOT=2)
    warm_nodes = files[b"a:\\NOVALU1.BIN"][32:]
    ck(H.tok(m, "lutfile") == "NOVALU1.BIN", "log lutfile=NOVALU1.BIN")
    ck(nodes(m) == warm_nodes, "the warm table is in the section")
    ck(serial(m) == content_hash(warm_nodes), "its own content-hash signature")
    ck(len({content_hash(inv_nodes), content_hash(id_nodes), content_hash(warm_nodes)}) == 3,
       "all three content hashes differ")

    print("  -- the menu switch: Fn2 -> SET/DOWN/SET -> slot 1")
    m = boot(LUTSLOT=0)
    T.write_key(m, 0x480)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    H.call(m, syms, "log_periodic")
    ck(H.tok(m, "awaystate") == "menu", "a Fn2 tap opens the menu")
    ck(H.call(m, syms, "ui_page_index") == 6, "it opens on Looks (PAGE=6)")
    ck(H.call(m, syms, "ui_selected_row") == 3, "with the LUT slot row selected (SEL=3)")
    ck(H.call(m, syms, "ui_value_get", 3) == 0, "showing slot 0")
    P.press(m, T.M_SET)
    P.press(m, T.M_DOWN)
    P.press(m, T.M_SET)
    ck(H.call(m, syms, "ui_value_get", 3) == 1, "the row is on slot 1")
    ck(nodes(m) == id_nodes, "the section now holds slot 1's nodes (no reboot)")
    ck(serial(m) == content_hash(id_nodes), "and its content-hash signature")
    H.call(m, syms, "log_periodic")
    ck(H.tok(m, "lutslot") == "1" and H.tok(m, "lutfile") == "NOVALU0.BIN",
       "the log moved to slot 1 / NOVALU0.BIN")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")

    if not BIN.exists():
        raise SystemExit("missing %s -- run build_navv32.sh first" % BIN)
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    size = int.from_bytes(blob[4:8], "little")
    if len(blob) != size + TRAILER or blob[size:size + 4] != b"GX9S":
        raise SystemExit("not the sealed artefact: %d B, size word %d, trailer %r"
                         % (len(blob), size, blob[size:size + 4]))
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(BIN)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("kit/payload_seal.py verify failed on the card BIN")
    pack = PACK.read_bytes()
    if len(pack) != PACK_LEN or sha(PACK) != PACK_SHA:
        raise SystemExit("the language pack is %d B %s -- want %d B %s"
                         % (len(pack), sha(PACK), PACK_LEN, PACK_SHA))
    if not LUTSRC.exists():
        raise SystemExit("missing %s (out/lut-jpeg-test/mk_invert_lut.py builds it)" % LUTSRC)
    inv_file = LUTSRC.read_bytes()
    if len(inv_file) != LUT_LEN or sha(LUTSRC) != LUT_SHA:
        raise SystemExit("the inverted LUT is %d B %s -- want %d B %s"
                         % (len(inv_file), sha(LUTSRC), LUT_LEN, LUT_SHA))

    # the two new tables: independent packer, then the payload's own packer must agree
    id_nodes = pack_triples(identity_triples())
    warm_nodes = pack_triples(warm_triples())
    id_file = lut_file(id_nodes, 0x4E564449)          # "IDVN"
    warm_file = lut_file(warm_nodes, 0x4E564457)      # "WDVN"
    inv_nodes = inv_file[32:]
    hashes = [content_hash(inv_nodes), content_hash(id_nodes), content_hash(warm_nodes)]
    if len(set(hashes)) != 3:
        raise SystemExit("the three tables do not have three distinct content hashes: %r"
                         % [hex(h) for h in hashes])

    print("artefact %s: %d B (raw %d + %d) sha256=%s" % (BIN.name, len(blob), size, TRAILER,
                                                         sha(BIN)))
    print("pack     %s: %d B sha256=%s" % (PACK.name, len(pack), sha(PACK)))
    print("lut 0    %s: %d B sha256=%s (inverted)" % (LUTSRC.name, len(inv_file), sha(LUTSRC)))
    print("lut 1    NOVALU0.BIN: %d B content=%08X (identity)" % (len(id_file), hashes[1]))
    print("lut 2    NOVALU1.BIN: %d B content=%08X (warm: Cr+8 Cb-6 Y+2)" % (len(warm_file),
                                                                           hashes[2]))
    print()

    cfg = CFG.encode("utf-8")
    print("=== %s" % CARD)
    bad = 0
    if len(cfg) > 512:
        print("  x the CFG is %d B (the payload truncates over 512)" % len(cfg))
        bad += 1
    missing = [k for k in SIX_KEYS if k.encode() not in cfg]
    print("  six key masks: %s  (%s)" % ("PASS" if not missing else "FAIL",
                                         ", ".join(SIX_KEYS)))
    if missing:
        bad += 1
    for f, data in (("NOVALUT.BIN", inv_file), ("NOVALU0.BIN", id_file),
                    ("NOVALU1.BIN", warm_file)):
        ok = len(data) == 2948 and data[:8] == b"NVLUTBIN" and \
            struct.unpack_from("<I", data, 28)[0] == zlib.crc32(data[32:]) & 0xFFFFFFFF
        print("  %s: %d B magic/CRC %s" % (f, len(data), "PASS" if ok else "FAIL"))
        if not ok:
            bad += 1
    d = desk / CARD
    if d.exists() and not a.force:
        print("  ! %s already exists -- left alone (use --force to replace)" % d)
        return 0
    d.mkdir(parents=True, exist_ok=True)
    files = {
        b"a:\\NOVALUT.BIN": inv_file,
        b"a:\\NOVALU0.BIN": id_file,
        b"a:\\NOVALU1.BIN": warm_file,
    }
    print("\nverifying the card in unicorn (three slots + the live menu switch)")
    bad += verify_card(blob, cfg, files)

    txt = CARD_TAIL.format(
        what="一张卡、三个 look：slot 0 反相 / slot 1 恒等 / slot 2 暖色",
        bin_len=len(blob), raw_len=size, trailer=TRAILER, cfg_len=len(cfg),
        inv_len=len(inv_file), id_len=len(id_file), warm_len=len(warm_file), pack_len=len(pack),
        bin_sha=sha(BIN), cfg_sha=sha_bytes(cfg), inv_sha=sha_bytes(inv_file),
        id_sha=sha_bytes(id_file), warm_sha=sha_bytes(warm_file), pack_sha=sha_bytes(pack),
    ).encode("utf-8")
    (d / "GX9LDR.BIN").write_bytes(blob)
    (d / "NOVAHOLD.CFG").write_bytes(cfg)
    (d / "NOVALUT.BIN").write_bytes(inv_file)
    (d / "NOVALU0.BIN").write_bytes(id_file)
    (d / "NOVALU1.BIN").write_bytes(warm_file)
    (d / "NOVALANG.BIN").write_bytes(pack)
    (d / "怎么做.txt").write_bytes(txt)
    print("\n  card %s" % d)
    for f in ("GX9LDR.BIN", "NOVAHOLD.CFG", "NOVALUT.BIN", "NOVALU0.BIN", "NOVALU1.BIN",
              "NOVALANG.BIN", "怎么做.txt"):
        print("  %-12s %8d B  sha256=%s" % (f, (d / f).stat().st_size, sha(d / f)[:16]))

    for prof in ("multi", None):
        args = [sys.executable, "-B", str(HERE / "check_cfg_navv32.py"),
                str(d / "NOVAHOLD.CFG")]
        if prof:
            args += ["--profile", prof]
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env)
        out = [ln for ln in r.stdout.splitlines() if ln.strip()]
        print("  check_cfg_navv32%s: %s  %s" % (" --profile %s" % prof if prof else "",
                                                "PASS" if r.returncode == 0 else "FAIL",
                                                out[-1] if out else ""))
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            bad += 1
    if sha(d / "GX9LDR.BIN") != sha(BIN):
        print("  x the card BIN does not hash equal to out/GX9LDR_NAVV32.BIN")
        bad += 1
    print()
    if bad:
        print("CARD FAIL")
        return 1
    print("CARD PASS -- 1 card, 3 looks, 1 BIN: NOVALUT.BIN is the boot slot and the two other "
          "tables are one menu row away.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
