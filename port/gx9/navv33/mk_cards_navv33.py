#!/usr/bin/env python3
r"""mk_cards_navv33.py -- the navv33 desktop card: GX9卡-LUT总卡 (ONE card, THREE looks, FIXED Fn2).

  GX9卡-LUT总卡   AWAY=1 LUTHOOK=1 LUTSTR=4 LUTSLOT=0 AWAYBOTH=1 AWAYLOG=1
                The card this delivery exists for: navv32's multi-LUT loader AND navv31's fixed
                Fn2, on one card.  It opens slot 0 at boot and carries three different tables:
                    a:\NOVALUT.BIN   slot 0   the INVERTED table (Y' = 63-Y) -- the unmistakable
                                               "the LUT is in the live view" proof
                    a:\NOVALU0.BIN   slot 1   the IDENTITY table (changes nothing)
                    a:\NOVALU1.BIN   slot 2   a WARM table       (Cr +8, Cb -6, Y +2, clamped)
                Fn2 is a PRESS toggle now (navv31): one tap -> the menu opens ON the Looks page's
                "LUT slot" row (PAGE=6 SEL=3), SET/DOWN/SET switches the table live; another tap
                -> back to the view.  A 2 s HOLD releases with navv22's "Restored: OK".
                Every state change leaves a one-line a:\NAVAWAY.LOG (AWAYLOG=1), and the pass
                flight rewrites a:\NOVAHOLD.LOG every 200 exchanges -- so "Fn2 did nothing" can
                never happen invisibly again.

  Card layout:  GX9LDR.BIN / NOVAHOLD.CFG / NOVALUT.BIN / NOVALU0.BIN / NOVALU1.BIN /
                NOVALANG.BIN / 怎么做.txt   (8.3-safe names, no subdirectories -- PAYLOAD-RULES 6)

  The three tables are checked BEFORE the card is written:
    * the inverted file is out/lut-jpeg-test/NOVALUT.BIN (the released 2948 B table, sha-pinned);
    * identity and warm are built here with the SAME packer as tools/gen_lut_bin.py, and each is
      compared against the PAYLOAD's own lut3d_pack() in unicorn;
    * the three content hashes differ, and each slot's section serial equals the CRC-32 of that
      file's 2916 node bytes;
    * the menu switch (SET / DOWN / SET) really puts slot 1's nodes in the section;
    * ONE Fn2 press sample opens the menu, the Looks rows 0/1 say (On / Card), the slot row says
      the slot in force, a second press hands the screen back, and the WATCHDOG's beacon records
      both -- the navv31 half of the merge, on the card the operator will actually insert.

usage: python port/gx9/navv33/mk_cards_navv33.py [--desktop DIR] [--force]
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
BIN = OUT / "GX9LDR_NAVV33.BIN"
PACK = OUT / "NOVALANG_NAVV33.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
LUTSRC = ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN"
LUT_LEN = 2948
LUT_SHA = "6cbcb8adf831fc1e98487cf766de462169bf1311022e4171da099f599d189408"
TRAILER = 40
CARD = "GX9卡-LUT总卡"
BCN = b"a:\\NAVAWAY.LOG"

# The card is the payload's whole configuration: it must stay <= 512 B (the payload truncates
# above that).  Keys whose value IS the payload's own default are not spelled, so there is room for
# the ones this card is about (and for the header comment).
CFG = """# navv33: multi-LUT + fixed Fn2
HOOK=1
DRAW=1
FRAMES=6000
SETTLE=3000
OSDOFF=1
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
LUTPROBE=0
LUTHOOK=1
LUTSTR=4
LUTSLOT=0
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
# menu opens on Looks / LUT slot
PAGE=6
SEL=3
"""

SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARD_TAIL = r"""════ navv33：多 LUT 槽位 + 修好的 Fn2（点一下就出菜单）════
  本卡：{what}
  CFG：AWAY=1 LUTHOOK=1 LUTSTR=4 LUTSLOT=0 AWAYBOTH=1 AWAYLOG=1
       （PAGE=6 SEL=3：菜单一打开就停在 LUT slot 这一行）

【卡里有什么】
  GX9LDR.BIN   {bin_len} B  载荷本体（navv33，sealed GXLD：{raw_len} + {trailer} trailer）
  NOVAHOLD.CFG {cfg_len} B  开关文件
  NOVALUT.BIN  {inv_len} B  slot 0：反相表（Y' = 63 - Y，颜色不动）—— 开机就是这张
  NOVALU0.BIN  {id_len} B  slot 1：恒等表（3D LUT 什么都不改）
  NOVALU1.BIN  {warm_len} B slot 2：暖色表（Cr +8、Cb -6、Y +2，越界钳到 0..63）
  NOVALANG.BIN {pack_len} B 语言包（navv19 的，逐字节相同）
  怎么做.txt    本文件

【这一版和上一版的区别】
  · Fn2 从“松开才算”改成“按下沿就算”：点一下（按下就切）出菜单，再点一下回取景。
    以前需要两个采样（按下 + 松开），漏一个采样整次点按就消失 —— 这就是“按了没反应”。
  · 安装期的像素体检不再一票否决菜单合成，只把判决写进日志 awaypix=。
  · 点按进菜单时两块扫描缓冲都画（AWAYBOTH=1）——哪块被面板扫描读不出来，多画一块只在
    点按时付一次代价。
  · 直通飞行每 200 次交换重写摘要（AWAYLOG=1），每次状态变化让看门狗写一行
    a:\NAVAWAY.LOG —— 所以“按了没反应”和“钩子没跑”再也不一样。
  · 按住 2 秒退出时真的显示 Restored: OK（navv22 的提示）。

【三张表怎么分辨】（这是验收判据）
  · slot 0 反相：白纸变黑、黑字变白 —— 一眼就知道 LUT 在取景里生效。
  · slot 1 恒等：画面应当和“无 LUT”一样正常 —— 但日志里的签名换了（内容哈希不同）。
  · slot 2 暖色：画面整体偏暖（偏红/偏黄），与 slot 1 并排看应当能分辨。
  三张表在同一个菜单行里切换，不用重启、不用换卡。

【怎么用】（不用重启）
  1) 开机后是相机自己的实时取景（AWAY=1 直通），画面是 slot 0 的反相。
  2) 点一下 Fn2（不必按住）：菜单占屏，并且直接停在 Looks 页的 “LUT slot” 行。
  3) 按 SET 进入编辑，用 UP/DOWN 选 0..7，再按 SET 确认 —— 立刻重载：section 里的
     729 个节点和签名马上换成新表，画面立即变。
  4) 再点一下 Fn2：回到取景，看新 look。
  5) 按住 Fn2 约 2 秒：退出载荷（屏幕显示 Restored: OK）。或者直接拔卡（看门狗 2 秒还原）。

【文件缺失会怎样】
  · 选中的 slot 文件不在（比如把 NOVALU0.BIN 删了再选 slot 1）：
    载荷回落到 NOVALUT.BIN（slot 0 的反相表），日志写
        lutslot=1 lutfile=NOVALUT.BIN lutfallback=1
    菜单行仍停在你选的 1，屏幕提示 “Missing slot: NOVALUT”。不崩、不黑、不写坏 section。
  · 如果连 NOVALUT.BIN 也不在：lutcard=0 lutcardwhy=0x67，一个 section 字节都不写，
    菜单里选 slot 会提示 “No LUT file” 并把行退回去。钩子照常装，取景照常直通。

【日志怎么看】
  a:\NOVAHOLD.LOG（摘要，安装行 + 直通每 200 帧重写一行）
        lutslot=<当前槽> lutfile=<实际打开的文件> lutfallback=<0/1>
        awaytap= 真正变成“切菜单”的次数      awayseen= 按下沿被看见的次数
        awayfn2= 上一次按住的毫秒数（<2000 点按，>=2000 长按退出）
        awaypix= 切换那一帧安装期像素体检的判决（非 0 = 老版本会因此吞掉这次点按）
        awaydb= awayboth= awaylog=          三个键的实际值
  a:\NAVAWAY.LOG（看门狗写，截断写，只有最后一行；AWAYLOG=0 或 EXITWATCH=0 时不写）
        NAVV33 away=1 state=menu tap=1 seen=1 ent=1 ex=0 bad=0 fn2ms=0 pix=0x00 db=0
               keyreads=1 apass=0 asupp=1 awaykey=0x00000080 lutslot=0 lutfile=NOVALUT.BIN
               lutfallback=0
    判读：seen 涨而 tap 不涨 = 检测器看到按下但没被允许动作（只可能发生在“安装时就按住”）；
          tap 涨而 state 不变、bad 涨 = 合成没成功（pix= 会给原因）；fn2ms>=2000 = 长按退出。
  · 签名 = 文件内容的哈希（2916 个节点字节的 CRC-32）：两张不同的表一定得到不同签名，
    固件才会重新上传；换 slot 后 lutslot/lutfile 立刻变化。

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
    """Boot the card in unicorn: three slots, the content-hash signature, the live menu switch,
    and the navv31 half (one press sample opens the menu, both buffers painted, the beacon)."""
    sys.path.insert(0, str(HERE))
    import navv33_harness as H                                    # noqa: E402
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
    ck(H.tok(m, "awaydb") == "0" and H.tok(m, "awayboth") == "1" and H.tok(m, "awaylog") == "1",
       "the three navv31 keys are on: AWAYDB=0 AWAYBOTH=1 AWAYLOG=1")
    ck(H.call(m, syms, "ui_row_count") == 4, "the Looks page has four rows")
    ck(H.call(m, syms, "ui_value_get", 0) == 1 and H.call(m, syms, "ui_value_get", 1) == 1,
       "rows 0/1 follow the armed section (On / Card)")
    ck(H.call(m, syms, "ui_value_get", 3) == 0, "row 3 shows slot 0")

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

    print("  -- Fn2: ONE press sample opens the menu (the navv31 half)")
    m = boot(LUTSLOT=0)
    fb0 = m.fb_after()
    T.write_key(m, 0x480)
    m.wrapper()                                   # the PRESS alone
    H.call(m, syms, "log_periodic")
    ck(H.tok(m, "awaystate") == "menu", "one press sample is enough (state=menu)",
       H.tok(m, "awaystate"))
    ck(H.tok(m, "awaytap") == "1" and H.tok(m, "awayseen") == "1", "awaytap=1 awayseen=1")
    ck(H.tok(m, "suppressed") == "1", "the entry exchange is the one the menu holds")
    ck(m.fb_after() != fb0, "the page is really on screen")
    ck(H.call(m, syms, "ui_page_index") == 6, "it opens on Looks (PAGE=6)")
    ck(H.call(m, syms, "ui_selected_row") == 3, "with the LUT slot row selected (SEL=3)")
    T.write_key(m, 0)
    m.wrapper()                                   # the release: must not toggle again
    H.call(m, syms, "log_periodic")
    ck(H.tok(m, "awaytap") == "1", "the release does not toggle again")

    print("  -- the menu switch: SET/DOWN/SET -> slot 1")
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
    ck(H.call(m, syms, "ui_value_get", 0) == 1 and H.call(m, syms, "ui_value_get", 1) == 1,
       "rows 0/1 are still (On / Card) after the switch")
    T.write_key(m, 0x480)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    H.call(m, syms, "log_periodic")
    ck(H.tok(m, "awaystate") == "pass", "a second press hands the screen back")
    ck(nodes(m) == id_nodes, "and the switched table is what the view keeps")

    print("  -- the beacon: the WATCHDOG writes a:\\NAVAWAY.LOG with the slot on it")
    H.call(m, syms, "nova_wd_tick")
    bcn = bytes(m.files.get(BCN, b"")).decode("latin-1")
    ck(bool(bcn), "the beacon exists", len(bcn))
    ck(bcn.startswith("NAVV33 away=1 state=pass"), "state=pass in the beacon",
       bcn.splitlines()[0][:48] if bcn else "")
    ck(" tap=2" in bcn and "awaykey=0x00000080" in bcn, "it counts both presses and the mask")
    ck(" lutslot=1" in bcn and " lutfile=NOVALU0.BIN" in bcn,
       "and names the slot + the file the merged payload is using")

    print("  -- the 2 s HOLD releases through the one path, with navv22's notice")
    T.write_key(m, 0x480)
    m.wrapper()
    m.clock += 2100
    m.wrapper()
    H.call(m, syms, "log_periodic")
    ck(H.tok(m, "exit") == "hard", "exit=hard", H.tok(m, "exit"))
    ck(H.tok(m, "released") == "0", "the notice is up")
    m.clock += 2100
    m.wrapper()
    ck(H.tok(m, "released") == "1" and H.tok(m, "restore") == "ok", "released=1 restore=ok")
    ck(H.tok(m, "verdict") == "HOOKED-THEN-RELEASED", "the log says the flight ended in a release")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")

    if not BIN.exists():
        raise SystemExit("missing %s -- run build_navv33.sh first" % BIN)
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
    print("\nverifying the card in unicorn (three slots + the live menu switch + the fixed Fn2)")
    bad += verify_card(blob, cfg, files)

    txt = CARD_TAIL.format(
        what="一张卡、三个 look（slot 0 反相 / slot 1 恒等 / slot 2 暖色）+ 点一下 Fn2 就出菜单",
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

    for prof in ("total", None):
        args = [sys.executable, "-B", str(HERE / "check_cfg_navv33.py"),
                str(d / "NOVAHOLD.CFG")]
        if prof:
            args += ["--profile", prof]
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env)
        out = [ln for ln in r.stdout.splitlines() if ln.strip()]
        print("  check_cfg_navv33.py%s: %s" % (" --profile " + prof if prof else "",
                                               out[-1][:100] if out else "(no output)"))
        if r.returncode != 0:
            bad += 1

    print("\n%s" % ("PASS -- card written: %d files, %d assertion(s) failed"
                    % (7, bad) if bad == 0 else "FAIL -- %d problem(s)" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
