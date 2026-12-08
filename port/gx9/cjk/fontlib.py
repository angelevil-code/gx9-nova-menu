"""Glyph rasterisers shared by gen/mkassets.py (resident fonts in src/assets.c) and gen/mklang.py (per-language glyph packs
in NOVALANG.BIN). 4-bit coverage, run-length coded exactly as gfx.c / s9menu.c decode it (see rle()).

GX9 port (ledger T141): one extra fallback face for the CJK blocks, used by barlow_face() and s9_glyph().
Only the CJK code ranges are routed to it; the upstream Latin / Noto / Symbols2 chain is unchanged."""
import os, unicodedata
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); BARLOW = os.path.join(HERE, 'fonts')
SYM2 = '/usr/share/fonts/noto/NotoSansSymbols2-Regular.ttf'
NOTO = '/usr/share/fonts/noto/NotoSans-Medium.ttf'; NOTO_SB = '/usr/share/fonts/noto/NotoSans-Medium.ttf'   # no SemiBold installed: Medium stands in for Barlow SemiBold; SYM2 = '/usr/share/fonts/noto/NotoSansSymbols2-Regular.ttf'
# ---- T141: CJK fallback. Noto Sans SC 2.002, SIL OFL 1.1, redistributable; path configurable for other hosts. ----
CJK_FONT_DEFAULT = r'C:\Windows\Fonts\Noto Sans SC (TrueType).otf'
CJK_RANGES = ((0x3000, 0x303f), (0x3400, 0x4dbf), (0x4e00, 0x9fff), (0xff00, 0xffef), (0x20000, 0x2fa1f))
def is_cjk(ch):
    """ch is in the CJK blocks: CJK Unified 4E00-9FFF, Ext A 3400-4DBF, CJK punctuation 3000-303F, fullwidth
    forms FF00-FFEF, Ext B+ 20000-2FA1F. Range test on purpose: probing has_glyph() for >20k CJK code points is slow."""
    c = ord(ch)
    return any(a <= c <= b for a, b in CJK_RANGES)
def cjk_font_path():
    """NOVA_CJK_FONT first, else the local Noto Sans SC. A missing file is a hard error, never an empty glyph pack."""
    p = os.environ.get('NOVA_CJK_FONT') or CJK_FONT_DEFAULT
    if not os.path.isfile(p):
        raise RuntimeError('CJK font not found: %r\n'
                           'set NOVA_CJK_FONT to a Noto Sans SC / Source Han Sans OTF (SIL OFL 1.1) and rebuild. '
                           'Refusing to build an empty CJK glyph pack.' % p)
    return p
_F = {}
def font(path, size):
    k = (path, size)
    if k not in _F: _F[k] = ImageFont.truetype(path, size)
    return _F[k]
def rle(values):
    out = bytearray(); i = 0; n = len(values)
    while i < n:
        v = values[i]; j = i
        if v == 0:
            while j < n and values[j] == 0 and j - i < 128: j += 1
            out.append(0x80 | (j - i - 1))
        else:
            while j < n and values[j] == v and j - i < 8: j += 1
            out.append(((j - i - 1) << 4) | v)
        i = j
    return out
def _render(f, ch):
    bb = f.getbbox(ch)
    if not bb or bb[2] <= bb[0]: return None
    im = Image.new('L', (bb[2] - bb[0] + 2, bb[3] - bb[1] + 2), 0); ImageDraw.Draw(im).text((1 - bb[0], 1 - bb[1]), ch, font=f, fill=255)
    return im.tobytes() + repr(bb).encode()
def has_glyph(f, ch):
    """the face has its own glyph for ch (not .notdef)"""
    if ch.isspace(): return True
    try:
        r = _render(f, ch)
        return r is not None and r != _render(f, '\u0378') and r != _render(f, '\U0010fffd')
    except Exception: return False
def is_script(ch): return 0x0370 <= ord(ch) <= 0x052f                    # Greek, Cyrillic (+ supplement): not in Barlow
_CMAP = {}
def _cmap(path):
    """Unicode cmap of a font, or None when fontTools is not installed (then a PIL probe is used instead)."""
    if path not in _CMAP:
        try:
            from fontTools.ttLib import TTFont
            cm = set()
            for t in TTFont(path, lazy=True)['cmap'].tables:
                if t.isUnicode(): cm.update(t.cmap)
            _CMAP[path] = cm
        except ImportError:
            _CMAP[path] = None
    return _CMAP[path]
def cjk_has_glyph(ch, size=20):
    """exact cmap membership (cached); PIL .notdef probe only on hosts without fontTools."""
    p = cjk_font_path(); cm = _cmap(p)
    if cm is not None: return ord(ch) in cm
    return has_glyph(font(p, size), ch)
def cjk_face(size, ch):
    """CJK face at the nominal design size; a character the face does not cover is a hard error (no silent box)."""
    fn = font(cjk_font_path(), size)
    if not ch.isspace() and not cjk_has_glyph(ch, size):
        raise RuntimeError('CJK font %r has no glyph for U+%04X %r: extend the font or drop that translation. '
                           'Refusing to write a .notdef/empty glyph into NOVALANG.BIN.' % (cjk_font_path(), ord(ch), ch))
    return fn
def barlow_face(file, size, ch):
    """(face, y offset, kind) used for ch: Barlow, else the CJK face for the CJK blocks, else Noto Sans scaled to
    Barlow's x-height on Barlow's baseline, else Symbols2.

    CJK rule (T141): the CJK face stays at the nominal size `size` (an ideograph is a full square: measured over the
    311 ideographs of lang/zh.txt, body height is up to 1.00 em and median 1.00 em in Noto Sans SC; matching Barlow's
    x-height would shrink it to ~0.54 em and matching cap height to ~0.75 em -- both look undersized next to Latin text).
    The baseline is Barlow's: both faces are measured from their own ascender line, so shifting by
    (Barlow ascent - CJK ascent) puts them on one baseline (measured -3/-3/-4/-4/-5/-8 px at 13/16/20/24/27/50 px)."""
    f0 = font(os.path.join(BARLOW, file), size)
    if is_cjk(ch):
        fn = cjk_face(size, ch)
        yo = f0.getmetrics()[0] - fn.getmetrics()[0]                      # same baseline as Barlow
        return fn, yo, 'cjk'
    if has_glyph(f0, ch): return f0, 0, None
    semi = 'SemiBold' in file or 'Bold' in file
    xb = f0.getbbox('x')[3] - f0.getbbox('x')[1]
    n0 = font(NOTO_SB if semi else NOTO, size); xn = n0.getbbox('x')[3] - n0.getbbox('x')[1]
    sz = max(6, round(size * xb / xn)); fn = font(NOTO_SB if semi else NOTO, sz)
    if not has_glyph(fn, ch): fn = font(SYM2, max(8, size - 2)); return fn, 0, 'sym'
    yo = f0.getmetrics()[0] - fn.getmetrics()[0]                          # same baseline
    return fn, yo, 'noto'
def barlow_glyph(file, size, ch):
    """-> (coverage list w*h of 0..15, bx, by, w, h, adv16) as build_font() lays it out (by from the top of the line)"""
    f0 = font(os.path.join(BARLOW, file), size); big = font(os.path.join(BARLOW, file), 512); scale = size / 512
    f, yo, kind = barlow_face(file, size, ch)
    adv16 = round(big.getlength(ch) * scale * 16) if kind is None else round(f.getlength(ch) * 16)
    bb = f.getbbox(ch)
    if bb is None or bb[2] <= bb[0] or bb[3] <= bb[1]: return [], 0, 0, 0, 0, adv16
    w, hh = bb[2] - bb[0], bb[3] - bb[1]
    im = Image.new('L', (w, hh), 0); ImageDraw.Draw(im).text((-bb[0], -bb[1]), ch, font=f, fill=255)
    if kind == 'sym': yo = (f0.getbbox('x')[3] - f.getbbox('x')[3]) if ch in '▲▼◀▶✓→←↑↓' else 0
    return [round(p * 15 / 255) for p in im.tobytes()], bb[0], bb[1] + yo, w, hh, adv16
def decompose(ch):
    """base letter + combining marks of a precomposed Latin letter, or None. i / j with a mark above take the dotless
    letter (ı, ȷ) as base, as fonts draw them (í = ı + acute, not a dot under the accent)"""
    d = unicodedata.normalize('NFD', ch)
    if len(d) < 2 or not ('A' <= d[0] <= 'Z' or 'a' <= d[0] <= 'z'): return None
    if any(unicodedata.category(m) != 'Mn' for m in d[1:]): return None
    if d[0] == 'i' and d[1] in '\u0300\u0301\u0302\u0303\u0304\u0306\u0308\u030c': return '\u0131'
    return d[0]
def comp_mark(file, size, ch, base):
    """the marks of ch as one bitmap placed for this letter: pixels of ch that are darker than in its base letter.
    -> (coverage list, bx, by, w, h) relative to the pen / top of line, or None (the face lacks ch)"""
    f0 = font(os.path.join(BARLOW, file), size)
    if not has_glyph(f0, ch): return None
    W, H, O = size * 4, size * 3, size
    a = Image.new('L', (W, H), 0); ImageDraw.Draw(a).text((O, O), ch, font=f0, fill=255)
    b = Image.new('L', (W, H), 0); ImageDraw.Draw(b).text((O, O), base, font=f0, fill=255)
    pa, pb = a.tobytes(), b.tobytes()
    d = bytes(x if x > y + 24 else 0 for x, y in zip(pa, pb))
    im = Image.frombytes('L', (W, H), d); bb = im.getbbox()
    if not bb: return None
    im = im.crop(bb)
    return [round(p * 15 / 255) for p in im.tobytes()], bb[0] - O, bb[1] - O, im.width, im.height
def s9_glyph(file, size, xscale, track16, ch):
    """F_S9L layout (s9_font() in mkassets.py): rendered at 4x, scaled down; -> (coverage, bx, by, w, h, adv16)
    T141: CJK blocks are drawn with the CJK face at 4x and the same downsample path; no Noto/Symbols2 lookup is tried."""
    if is_cjk(ch):
        f = cjk_face(size * 4, ch); big = f; yo = 0
    else:
        big = font(file, size * 4); fs = font(SYM2, size * 4)
        f = big
        if (not has_glyph(big, ch) and ch not in ' \xa0') or ch in '✓▲▼◀▶↩': f = fs
        yo = round((big.getbbox('x')[3] - fs.getbbox('x')[3]) / 4) if f is fs and ch in '▲▼◀▶✓→←↑↓↩' else 0
    adv16 = round(f.getlength(ch) / 4 * xscale * 16) + track16
    bb = f.getbbox(ch)
    if bb is None or bb[2] <= bb[0] or bb[3] <= bb[1]:
        if is_cjk(ch) and not ch.isspace():
            raise RuntimeError('CJK font %r rendered an empty bitmap for U+%04X %r' % (cjk_font_path(), ord(ch), ch))
        return [], 0, 0, 0, 0, adv16
    x0 = bb[0] - (bb[0] % 4); y0 = bb[1] - (bb[1] % 4)
    W4 = bb[2] - x0; H4 = bb[3] - y0; W4 += (-W4) % 4; H4 += (-H4) % 4
    im = Image.new('L', (W4, H4), 0); ImageDraw.Draw(im).text((-x0, -y0), ch, font=f, fill=255)
    w = max(1, round(W4 / 4 * xscale)); hh = H4 // 4
    im = im.resize((w, hh), Image.LANCZOS); bbx = im.getbbox()
    if not bbx: return [], 0, 0, 0, 0, adv16
    im = im.crop(bbx)
    return [round(p * 15 / 255) for p in im.tobytes()], round(x0 / 4 * xscale) + bbx[0], y0 // 4 + bbx[1] + yo, im.width, im.height, adv16
# the fonts NOVA draws translated text with, in the order of the glyph packs of NOVALANG.BIN (i18n.c FONTS[])
TEXT_FONTS = [('F_XS', 'Barlow-SemiBold.ttf', 13), ('F_SM', 'Barlow-Medium.ttf', 16), ('F_MD', 'Barlow-Medium.ttf', 20), ('F_MDB', 'Barlow-SemiBold.ttf', 20),
              ('F_LG', 'Barlow-SemiBold.ttf', 27), ('F_ROW', 'Barlow-Medium.ttf', 24), ('F_XL', 'BarlowCondensed-SemiBold.ttf', 50)]
S9L = ('F_S9L', NOTO, 30, 1.0, 16)
def lang_chars(langdir):
    """every character used by the translations in lang/*.txt (translation lines only)"""
    out = set()
    for fn in sorted(os.listdir(langdir)):
        if fn.endswith('.txt') and fn != 'en.txt':
            for line in open(os.path.join(langdir, fn), encoding='utf-8'):
                if line.startswith('= ') or line.startswith('=? '): out |= set(line.split(' ', 1)[1].rstrip('\n'))
    return out
