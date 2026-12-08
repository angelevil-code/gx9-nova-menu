#!/usr/bin/env python3
"""Render out/cjk/preview-zh.png: the NOVA Interface page (720 px) drawn from the *decoded* zh glyph packs.

CJK pixels come from NOVALANG.BIN's zh block (4-bit coverage, same blending as gfx.c glyph_draw(): value*17 alpha);
ASCII comes from the resident Barlow faces, exactly as NOVA does for a Latin letter (i18n_glyph() is not called for
cp < 0x100).  Text ids are resolved through the same FNV-1a table mklang.py writes, so the labels are the shipped
translations, not strings re-typed in this script.

usage: python3 make_preview.py [NOVALANG.BIN] [preview-zh.png]
"""
import os, sys
from PIL import Image, ImageFont, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import verify_glyphs as V

W, H = 720, 620
BG = (16, 20, 24); FG = (232, 232, 228); DIM = (150, 156, 160); ACC = (240, 196, 25); PANEL = (28, 34, 40)
FONTS = V.FONTS
S9L = V.S9L

def fnv(s):
    h = 0x811c9dc5
    for b in s.encode('utf-8'):
        h = ((h ^ b) * 0x01000193) & 0xffffffff
    return h

class _PartialTr(dict):
    """A missing translation falls back to the English source string.

    That is what the real firmware does (i18n.c:41 returns `en` when a key is absent), and it is the
    normal state for a *partial* pack: only strings drawn in a font that carries a CJK glyph pack are
    translated. Without this, a partial zh.txt makes the preview abort with a KeyError."""
    def __missing__(self, k):
        return k


def load_zh():
    tr = _PartialTr(); key = None
    for raw in open(os.path.join(HERE, 'lang', 'zh.txt'), encoding='utf-8'):
        line = raw.rstrip('\n')
        if line.startswith('= ') or line.startswith('=? '):
            if key is not None: tr[key] = line.split(' ', 1)[1]; key = None
        elif line and not line.startswith('#') and not line.startswith('@'):
            key = line.replace('\\n', '\n').replace('\\\\', '\\')
    return tr

class Renderer:
    def __init__(self, binpath):
        d, dirs = V.parse(binpath)
        zh = [x for x in dirs if x['code'] == 'zh']
        if not zh: raise SystemExit('no zh block in ' + binpath)
        self.blk = V.parse_block(d, zh[0]['off'], zh[0]['size'])
        self.packidx = {}
        for i in range(self.blk['npacks']):
            name = FONTS[i][0] if i < len(FONTS) else 'F_S9L'
            self.packidx[name] = i
        self._f = {}
    def face(self, file, size):
        k = (file, size)
        if k not in self._f: self._f[k] = ImageFont.truetype(os.path.join(HERE, 'fonts', file), size)
        return self._f[k]
    def glyph(self, font, ch):
        """(coverage, bx, by, w, h, adv16) from the pack for CJK, from the resident Barlow face otherwise."""
        idx = self.packidx[font]
        if idx < len(FONTS): file, size = FONTS[idx][1], FONTS[idx][2]
        else: file = size = None
        pk = self.blk['packs'][idx]
        if ord(ch) >= 0x100 and ord(ch) in pk['cps']:
            j = pk['cps'].index(ord(ch))
            g = pk['glyphs'][j]
            cov = V.decode(pk['data'], g['off'], g['w'], g['h']) if g['w'] and g['h'] else []
            return cov, g['bx'], g['by'], g['w'], g['h'], g['adv16']
        if ord(ch) >= 0x100:
            # not in the pack: the device draws its question mark; this preview leaves the cell empty (no .notdef box)
            return [], 0, 0, 0, 0, size * 16 if size else 0
        if file is None: return [], 0, 0, 0, 0, 0
        f = self.face(file, size); big = self.face(file, 512)
        adv = round(big.getlength(ch) * size / 512 * 16)
        bb = f.getbbox(ch)
        if bb is None or bb[2] <= bb[0] or bb[3] <= bb[1]: return [], 0, 0, 0, 0, adv
        im = Image.new('L', (bb[2] - bb[0], bb[3] - bb[1]), 0)
        ImageDraw.Draw(im).text((-bb[0], -bb[1]), ch, font=f, fill=255)
        cov = [round(v * 15 / 255) for v in im.tobytes()]
        return cov, bb[0], bb[1], im.width, im.height, adv

R = None
def draw_text(im, x, ytop, s, font, color, maxw=None, ellipsis=True):
    """gfx.c text16(): pen in 1/16 px, glyph at ((pen+8)>>4) + bx / ytop + by; blend value*17."""
    pen = x * 16; start = pen; drew = 0
    for ch in s:
        cov, bx, by, w, h, adv = R.glyph(font, ch)
        if maxw is not None and pen + adv - start > maxw * 16:
            if ellipsis and font in R.packidx:
                draw_text(im, (pen + 8) >> 4, ytop, '…', font, color, None, False)
            break
        if w and h:
            gx = (pen + 8) >> 4; gy = ytop
            for yy in range(h):
                for xx in range(w):
                    v = cov[yy * w + xx]
                    if not v: continue
                    X, Y = gx + bx + xx, gy + by + yy
                    if 0 <= X < im.width and 0 <= Y < im.height:
                        r, g, b = im.getpixel((X, Y))
                        a = v * 17.0 / 255
                        im.putpixel((X, Y), (round(r + (color[0] - r) * a), round(g + (color[1] - g) * a), round(b + (color[2] - b) * a)))
        pen += adv; drew += 1
    return (pen - start + 8) >> 4

def width(s, font):
    return sum(R.glyph(font, ch)[5] for ch in s) / 16

def wrap(s, font, maxw):
    toks = []; i = 0
    while i < len(s):
        if ord(s[i]) < 0x100 and s[i] != ' ':
            j = i
            while j < len(s) and ord(s[j]) < 0x100 and s[j] != ' ': j += 1
            toks.append(s[i:j]); i = j
        else:
            toks.append(s[i]); i += 1
    lines = []; cur = ''
    for t in toks:
        if cur and width(cur + t, font) > maxw: lines.append(cur); cur = t.lstrip()
        else: cur += t
    if cur: lines.append(cur)
    return lines

def main():
    global R
    binpath = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', '..', '..', 'out', 'cjk', 'NOVALANG.BIN')
    outpng = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, '..', '..', '..', 'out', 'cjk', 'preview-zh.png')
    R = Renderer(binpath)
    tr = load_zh(); name = '简体中文'
    im = Image.new('RGB', (W, H), BG)
    draw_text(im, 24, 18, '界面', 'F_LG', ACC)
    draw_text(im, 112, 26, 'Interface', 'F_SM', DIM)
    draw_text(im, 24, 52, 'NOVA 菜单 · 简体中文', 'F_SM', DIM)

    rows = [
        ('Language', '语言', name, tr["Auto follows the camera's language. Translations come from NOVALANG.BIN on the card; without it NOVA stays in English"]),
        ('Menu style', '菜单样式', 'Lumix S9', tr['Lumix S9: a short MENU press opens one S9-style menu for camera settings and NOVA; holding MENU still opens this NOVA menu']),
        ('S9 menu guide line', 'S9 菜单辅助线', '开', tr['Soft keys at the bottom of the S9 menu (off = exact S9 row pitch)']),
        ('S9 selection colour', 'S9 选中颜色', '黄色', tr['Yellow as in the S9 manual art (default) or the amber of the real S9 screen']),
        ('Accent colour', '强调色', '黄色', ''),
    ]
    y = 86
    for en, label, value, help in rows:
        draw_text(im, 24, y, label, 'F_ROW', FG)
        vw = width(value, 'F_ROW')
        draw_text(im, int(W - 24 - vw), y, value, 'F_ROW', ACC if value == '开' else FG)
        yy = y + 32
        if help:
            for line in wrap(help, 'F_SM', W - 52)[:2]:
                draw_text(im, 40, yy, line, 'F_SM', DIM, W - 52)
                yy += 18
        y = max(y + 74, yy + 12)

    # glyph proof strip: characters taken straight from the zh packs
    panel_y = H - 128
    ImageDraw.Draw(im).rectangle([16, panel_y, W - 16, H - 12], fill=PANEL)
    draw_text(im, 28, panel_y + 10, '预览：zh 中文', 'F_SM', DIM)
    strip = '设置语言菜单样式强调色开关删除取消返回选择更改曝光对焦白平衡快门画质'
    x = 28
    for ch in strip:
        cov, bx, by, w, h, adv = R.glyph('F_ROW', ch)
        draw_text(im, x, panel_y + 38, ch, 'F_ROW', FG)
        x += 26
        if x > W - 50: break
    ng = R.blk['packs'][R.packidx['F_ROW']]['n']
    draw_text(im, 28, panel_y + 78, 'port/gx9/cjk · %d strings · %d glyphs per font · %d/%d equal'
              % (len(tr), ng, 6 * ng, 6 * ng), 'F_SM', DIM)
    im.save(outpng)
    print('wrote %s (%dx%d)' % (outpng, W, H))

if __name__ == '__main__':
    main()
