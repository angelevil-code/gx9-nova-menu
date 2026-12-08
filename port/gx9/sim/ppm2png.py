#!/usr/bin/env python3
"""ppm2png.py -- turn the simulator's PPM screenshots into PNGs plus one contact sheet.

The simulator writes P6 PPM (720x480, no alpha) because it has no image library on purpose;
this script is the host-side converter (Pillow), the same job readme_shots.py does with
Image.open(...).save(...).

usage: python ppm2png.py <ppm-dir> <png-dir> <prefix> [name...]
       names give the contact sheet order (2 columns); default = every .ppm, sorted.
"""
import os
import sys

from PIL import Image, ImageDraw


def main():
    if len(sys.argv) < 4:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    indir, outdir, prefix = sys.argv[1], sys.argv[2], sys.argv[3]
    want = sys.argv[4:]
    os.makedirs(outdir, exist_ok=True)
    have = sorted(f[:-4] for f in os.listdir(indir) if f.lower().endswith('.ppm'))
    order = [n for n in want if n in have] + [n for n in have if n not in want]
    made = []
    for n in order:
        im = Image.open(os.path.join(indir, n + '.ppm')).convert('RGB')
        dst = os.path.join(outdir, '%s%s.png' % (prefix, n))
        im.save(dst, optimize=True)
        made.append((n, dst, im.size))
        print('ppm2png: %-18s %s  %dx%d  %d B' % (n, dst, im.size[0], im.size[1], os.path.getsize(dst)))
    # contact sheet: 2 columns, 8 px gutter, 18 px label strip, half scale
    if made:
        cols = 2
        tiles = made[:6]
        tw, th = tiles[0][2][0] // 2, tiles[0][2][1] // 2
        rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new('RGB', (cols * tw + (cols + 1) * 8, rows * (th + 18) + (rows + 1) * 8), (24, 24, 26))
        d = ImageDraw.Draw(sheet)
        for i, (n, dst, size) in enumerate(tiles):
            im = Image.open(dst).convert('RGB').resize((tw, th), Image.LANCZOS)
            x = 8 + (i % cols) * (tw + 8)
            y = 8 + (i // cols) * (th + 18 + 8)
            sheet.paste(im, (x, y))
            d.text((x + 2, y + th + 3), n, fill=(200, 200, 200))
        out = os.path.join(outdir, '%scontact-sheet.png' % prefix)
        sheet.save(out, optimize=True)
        print('ppm2png: contact sheet %s %dx%d' % (out, sheet.size[0], sheet.size[1]))
    return 0 if made else 1


if __name__ == '__main__':
    sys.exit(main())
