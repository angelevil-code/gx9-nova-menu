"""ui_oracle_zh.py -- the same page oracle as ui_oracle.py, but with the card language pack applied.

Why this exists
---------------
The English page has a pixel-exact oracle (ui_oracle.py re-implements gfx.c's blending, RLE and
kerning).  The Chinese build was verified only *differentially* until now ("the pack changes 24,393
bytes") -- which proves the language layer is wired in, but not that the right glyphs land in the
right pixels.  This module closes that: it draws the Chinese page independently and the test compares
it against the payload's framebuffer pixel for pixel.

How it stays faithful to the firmware (no new abstractions invented)
--------------------------------------------------------------------
gfx.c translates at its public text entry points and falls back to the language's glyph pack for a
code point the built-in font lacks (`tr()` / `i18n_glyph()`, gfx.c:178-186, 166).  So here:
  * every drawn string goes through tr() at Canvas.text16 / Canvas.text_w -- the same two chokepoints;
  * ui_wrap() translates the whole text *before* it wraps it (ui.c:165 `s = tr(s)`), so Page.wrap_c is
    patched the same way here -- a wrapped line is a fragment and would never match an id in the pack;
  * a pack glyph is appended to its font's glyph list, and the glyph list stays the sole lookup --
    exactly what `i18n_glyph()` returning a glyph does, except here it is merged into the font;
  * the pack's RLE blob is appended to asset_blob and the glyph offsets are shifted, so glyph_draw's
    decoder reads it with no change.

Fonts with no pack are left untouched: upstream's own rule (`mklang.py`) is that F_MDB borrows F_MD
and F_XL borrows F_LG, and NOVA draws '?' for a letter it cannot find.  F_S9L is the one font the GX9
pack still leaves empty; this page draws Chinese in F_XS/F_SM/F_MD/F_LG/F_ROW.

Usage
-----
    import ui_oracle_zh
    osd_rows, info = ui_oracle_zh.render_zh("out/cjk/NOVALANG.BIN")
    # osd_rows is a list of 480 rows of 720 0xRRGGBBAA words, ready for expected_fb_patch()
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ui_oracle as O                      # noqa: E402  the verified English oracle

PACK_NAMES = ["F_XS", "F_SM", "F_MD", "F_MDB", "F_LG", "F_ROW", "F_XL", "F_S9L"]
DIRENT = 44


def _fnv(s: str) -> int:
    h = 0x811C9DC5
    for b in s.encode("utf-8"):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h


def load_pack(path, lang=None):
    """parse NLNG/NOVALANG.BIN -> {ent: {id: off}, texts: bytes, packs: [...]}"""
    d = open(path, "rb").read()
    if d[:4] != b"NLNG":
        raise SystemExit(f"{path}: not an NLNG file")
    n = struct.unpack_from("<H", d, 6)[0]
    off = size = 0
    for i in range(n):
        e = 8 + i * DIRENT
        code = d[e:e + 2].rstrip(b"\0").decode("latin1")
        o, s = struct.unpack_from("<II", d, e + 4)
        if (lang is None and not off) or (lang and code == lang):
            off, size = o, s
            if lang:
                break
    if not off:
        raise SystemExit(f"{path}: no block{'' if lang is None else ' for ' + lang}")
    blk = d[off:off + size]
    if blk[:4] != b"LBLK":
        raise SystemExit("block is not LBLK")
    nstr, npacks, textb = struct.unpack_from("<III", blk, 4)
    pos = 16
    ents = {}
    for i in range(nstr):
        gid, eoff = struct.unpack_from("<II", blk, pos + 8 * i)
        ents[gid] = eoff
    pos += nstr * 8
    texts = blk[pos:pos + textb]
    pos += (textb + 3) // 4 * 4
    packs = {}
    for i in range(npacks):
        ng, nb = struct.unpack_from("<II", blk, pos)
        pos += 8
        cps = list(struct.unpack_from("<%dH" % ng, blk, pos)) if ng else []
        pos += (ng * 2 + 3) // 4 * 4
        gl = [struct.unpack_from("<IbbBBH", blk, pos + 12 * j) for j in range(ng)]
        pos += ng * 12
        blob = blk[pos:pos + nb]
        pos += (nb + 3) // 4 * 4
        if ng:
            packs[PACK_NAMES[i] if i < len(PACK_NAMES) else f"#{i}"] = {"cp": cps, "g": gl, "blob": blob}
    return {"ents": ents, "texts": texts, "packs": packs}


def make_tr(pack):
    """i18n.c:41 -- the English string when the id is absent, the translation when it is there."""
    def tr(en: str) -> str:
        if not en:
            return en
        o = pack["ents"].get(_fnv(en))
        if o is None:
            return en
        t = pack["texts"][o:]
        end = t.find(b"\0")
        return t[:end if end >= 0 else len(t)].decode("utf-8")
    return tr


def merge_packs(data, pack):
    """append each pack's glyphs to its font and its blob to asset_blob (offsets shifted)

    The oracle's load_data() builds F_XS F_SM F_ROW F_MDB F_LG -- there is no F_MD font object, exactly
    as there is no separate F_MD entry in the C font table used by the page.  The firmware's rule
    (i18n.c:57, mklang.py's forced empty F_MDB pack) is that F_MDB *borrows* the F_MD pack, so the
    F_MD pack is attached to F_MDB here.  F_XL does not appear in the page, so its pack is ignored.
    """
    fonts, blob = data["fonts"], bytearray(data["blob"])
    added = {}
    borrow = {"F_MD": "F_MDB"}              # i18n.c: `if (f->g == F_MDB.g && !packs[3].n) f = &F_MD;`
    for name, p in pack["packs"].items():
        f = fonts.get(name) or fonts.get(borrow.get(name, ""))
        if f is None:
            continue
        base = len(blob)
        blob += p["blob"]
        for j, (goff, bx, by, w, h, adv) in enumerate(p["g"]):
            f.g.append((base + goff, bx, by, w, h, adv))
            f.cp.append(p["cp"][j])
        f.n = len(f.cp)                      # find() scans range(self.n): the pack glyphs must be inside
        # the kerning table only covers the built-in glyphs.  A pack glyph has no kern pairs (upstream
        # keeps them in a per-language table only for the languages it ships); pad ks so the lookup is a
        # legal, empty range instead of an out-of-bounds index.
        need = len(f.cp) + 1
        if len(f.ks) < need:
            f.ks = list(f.ks) + [0] * (need - len(f.ks))
        added[name] = len(p["cp"])
    data["blob"] = bytes(blob)
    return data, added


def render_zh(pack_path, lang=None, data=None):
    """-> (osd rows 480x720, info dict).  Draws the Chinese Interface page through the same code path
    the English oracle uses, with tr() applied at the two text chokepoints."""
    pack = load_pack(pack_path, lang)
    tr = make_tr(pack)
    data = data if data is not None else O.load_data()
    data, added = merge_packs(data, pack)

    # translate every string the page draws, at the chokepoint gfx.c uses
    orig16, origw = O.Canvas.text16, O.Canvas.text_w
    # caption() lives on Page(Canvas), not on Canvas -- find its owner instead of assuming
    cap_owner = O.Page if hasattr(O.Page, "caption") else O.Canvas
    orig_caption = getattr(cap_owner, "caption", None)

    def text16(self, f, x, ytop, s, c, track, draw):
        return orig16(self, f, x, ytop, tr(s), c, track, draw)

    def text_w(self, f, s, track=0):
        return origw(self, f, tr(s), track)

    # gfx.c:199 -- g_upper() is the "upper case of a *translated* text", so the caption must be
    # translated BEFORE it is uppercased.  Order matters as soon as a language is loaded: with the
    # pack, tr("Language") is "语言", upper() leaves it alone, and F_XS (no CJK pack) then draws two
    # '?' -- exactly what the payload does.  Uppercasing first would test "LANGUAGE", which is not a
    # key in the pack and would silently hide this case.
    def caption(self, cx, y, s, maxw):
        return orig_caption(self, cx, y, tr(s), maxw)

    # ui.c:165 -- ui_wrap() translates the WHOLE text before splitting it; the port's wrap_c now does
    # the same (`s = tr(s)`), so the oracle has to model it.  This is not redundant with the chokepoint
    # patch: by the time wrap_c draws, the string is already cut into fragments, and a fragment is not
    # an id in the pack -- without this the help line would stay English on BOTH sides and the test
    # would happily pass while the screen is wrong ("two sides wrong together").
    orig_wrap = O.Page.wrap_c

    def wrap_c(self, f, s, x, y, w, lh, c, maxlines):
        return orig_wrap(self, f, tr(s), x, y, w, lh, c, maxlines)

    O.Canvas.text16, O.Canvas.text_w = text16, text_w
    if orig_caption is not None:
        cap_owner.caption = caption
    O.Page.wrap_c = wrap_c
    try:
        px, info = O.render_page(data)
    finally:
        O.Canvas.text16, O.Canvas.text_w = orig16, origw
        if orig_caption is not None:
            cap_owner.caption = orig_caption
        O.Page.wrap_c = orig_wrap

    info["glyphs_added"] = added
    info["strings_translated"] = sum(1 for s in _page_strings() if tr(s) != s)
    flat = O.osd_frame(px)
    rows = [flat[y * O.SCR_W:(y + 1) * O.SCR_W] for y in range(O.SCR_H)]
    assert len(flat) == O.SCR_W * O.SCR_H, len(flat)
    return rows, info


def _page_strings():
    out = [O.PAGE_TITLE, O.PAGE_CLOCK]
    for it in O.ITEMS:
        out.append(it["label"])
        out.extend(it["choices"])
        if it.get("help"):
            out.append(it["help"])
    return out


if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
    rows, info = render_zh(os.path.join(root, "out", "cjk", "NOVALANG.BIN"))
    print("glyphs added per font:", info["glyphs_added"])
    print("strings translated   :", info["strings_translated"], "/", len(_page_strings()))
    print("text calls           :", info["text_calls"], "glyph draws:", info["glyph_draws"])
    # write a PNG for the eye
    try:
        from PIL import Image
        img = Image.new("RGB", (O.SCR_W, O.SCR_H))
        img.putdata([((w >> 24) & 255, (w >> 16) & 255, (w >> 8) & 255) for row in rows for w in row])
        out = os.path.join(root, "out", "cjk", "oracle-zh.png")
        img.save(out)
        print("wrote", os.path.relpath(out, root))
    except ImportError:
        print("(PIL missing: skipped the PNG)")
