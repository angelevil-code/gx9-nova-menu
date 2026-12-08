#!/usr/bin/env python3
"""Independent verifier for the zh block of out/cjk/NOVALANG.BIN (ledger T141).

What it does
  1. parses the NLNG directory + LBLK block from scratch (no mklang/fontlib import),
  2. rebuilds every text id with its own FNV-1a and checks the id table, text offsets and UTF-8,
  3. decodes every glyph's 4-bit inline RLE, re-encodes it and checks the bytes round-trip,
  4. re-rasterises every packed character directly with PIL -- Barlow packs at the nominal size on Barlow's
     baseline; the F_S9L pack through the same 4x -> LANCZOS downsample that s9_font() uses -- quantises with
     round(p*15/255) and compares coverage, bx, by, w, h and adv16 field by field,
  5. prints a >=20 character sample table and writes a JSON summary.

usage: python3 verify_glyphs.py <NOVALANG.BIN> [verify.json]
"""
import os, sys, json, struct
from PIL import Image, ImageDraw, ImageFont

CJK_DEFAULT = r'C:\Windows\Fonts\Noto Sans SC (TrueType).otf'
# must match the order mklang.py writes: fontlib.TEXT_FONTS + F_S9L
FONTS = [('F_XS', 'Barlow-SemiBold.ttf', 13), ('F_SM', 'Barlow-Medium.ttf', 16), ('F_MD', 'Barlow-Medium.ttf', 20),
         ('F_MDB', 'Barlow-SemiBold.ttf', 20), ('F_LG', 'Barlow-SemiBold.ttf', 27), ('F_ROW', 'Barlow-Medium.ttf', 24),
         ('F_XL', 'BarlowCondensed-SemiBold.ttf', 50)]
S9L = ('F_S9L', 30, 1.0, 16)
HERE = os.path.dirname(os.path.abspath(__file__))

def cjk_path():
    p = os.environ.get('NOVA_CJK_FONT') or CJK_DEFAULT
    if not os.path.isfile(p): sys.exit('CJK font not found: %r' % p)
    return p

def is_cjk(ch):
    c = ord(ch)
    return (0x3000 <= c <= 0x303f or 0x3400 <= c <= 0x4dbf or 0x4e00 <= c <= 0x9fff
            or 0xff00 <= c <= 0xffef or 0x20000 <= c <= 0x2fa1f)

def fnv(s):
    h = 0x811c9dc5
    for b in s.encode('utf-8'):
        h = ((h ^ b) * 0x01000193) & 0xffffffff
    return h

def rle(vals):
    out = bytearray(); i = 0; n = len(vals)
    while i < n:
        v = vals[i]; j = i
        if v == 0:
            while j < n and vals[j] == 0 and j - i < 128: j += 1
            out.append(0x80 | (j - i - 1))
        else:
            while j < n and vals[j] == v and j - i < 8: j += 1
            out.append(((j - i - 1) << 4) | v)
        i = j
    return bytes(out)

def decode(blob, off, w, h):
    vals = []; p = off; n = w * h
    while len(vals) < n:
        if p >= len(blob): raise ValueError('RLE ran past blob for %dx%d at %d' % (w, h, off))
        b = blob[p]; p += 1
        if b & 0x80: vals.extend([0] * ((b & 0x7f) + 1))
        else: vals.extend([b & 15] * ((b >> 4) + 1))
    if len(vals) != n: raise ValueError('RLE produced %d values for %dx%d at %d' % (len(vals), w, h, off))
    return vals

def parse(path):
    d = open(path, 'rb').read()
    if d[:4] != b'NLNG': raise SystemExit('not NLNG')
    ver, cnt = struct.unpack_from('<HH', d, 4)
    if ver != 1: raise SystemExit('bad version %d' % ver)
    dirs = []
    for i in range(cnt):
        o = 8 + 44 * i
        code = d[o:o + 4].split(b'\0')[0].decode('ascii')
        off, size = struct.unpack_from('<II', d, o + 4)
        name = d[o + 12:o + 44].split(b'\0')[0].decode('utf-8')
        dirs.append(dict(code=code, off=off, size=size, name=name))
    return d, dirs

def parse_block(d, off, size):
    b = d[off:off + size]
    if b[:4] != b'LBLK': raise SystemExit('block is not LBLK')
    nstr, npacks, textbytes = struct.unpack_from('<III', b, 4)
    p = 16
    ents = [struct.unpack_from('<II', b, p + 8 * i) for i in range(nstr)]; p += 8 * nstr
    pool = b[p:p + textbytes]; p += (textbytes + 3) & ~3
    packs = []
    for i in range(npacks):
        n, blob = struct.unpack_from('<II', b, p); p += 8
        cps = list(struct.unpack_from('<%dH' % n, b, p)); p += (2 * n + 3) & ~3
        glyphs = []
        for j in range(n):
            goff, bx, by, w, h, adv16 = struct.unpack_from('<IbbBBH', b, p + 12 * j)
            glyphs.append(dict(off=goff, bx=bx, by=by, w=w, h=h, adv16=adv16))
        p += 12 * n
        data = b[p:p + blob]; p += (blob + 3) & ~3
        packs.append(dict(n=n, blobbytes=blob, cps=cps, glyphs=glyphs, data=data))
    if p > size: raise SystemExit('block overran: %d > %d' % (p, size))
    return dict(nstr=nstr, npacks=npacks, textbytes=textbytes, ents=ents, pool=pool, packs=packs)

def raster_barlow(size, file, ch):
    f0 = ImageFont.truetype(os.path.join(HERE, 'fonts', file), size)
    if is_cjk(ch):
        f = ImageFont.truetype(cjk_path(), size)
        yo = f0.getmetrics()[0] - f.getmetrics()[0]              # Barlow ascent baseline
    else:
        f = f0; yo = 0
    adv16 = round(f.getlength(ch) * 16)
    bb = f.getbbox(ch)
    if bb is None or bb[2] <= bb[0] or bb[3] <= bb[1]: return [], 0, 0, 0, 0, adv16
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    im = Image.new('L', (w, h), 0); ImageDraw.Draw(im).text((-bb[0], -bb[1]), ch, font=f, fill=255)
    return [round(v * 15 / 255) for v in im.tobytes()], bb[0], bb[1] + yo, w, h, adv16

def raster_s9(size, xscale, track16, ch):
    f = ImageFont.truetype(cjk_path(), size * 4)                 # s9_font(): 4x layout
    adv16 = round(f.getlength(ch) / 4 * xscale * 16) + track16
    bb = f.getbbox(ch)
    if bb is None or bb[2] <= bb[0] or bb[3] <= bb[1]: return [], 0, 0, 0, 0, adv16
    x0 = bb[0] - (bb[0] % 4); y0 = bb[1] - (bb[1] % 4)
    W4 = bb[2] - x0; H4 = bb[3] - y0; W4 += (-W4) % 4; H4 += (-H4) % 4
    im = Image.new('L', (W4, H4), 0); ImageDraw.Draw(im).text((-x0, -y0), ch, font=f, fill=255)
    w = max(1, round(W4 / 4 * xscale)); hh = H4 // 4
    im = im.resize((w, hh), Image.LANCZOS); bbx = im.getbbox()
    if not bbx: return [], 0, 0, 0, 0, adv16
    im = im.crop(bbx)
    return [round(v * 15 / 255) for v in im.tobytes()], round(x0 / 4 * xscale) + bbx[0], y0 // 4 + bbx[1], im.width, im.height, adv16

def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', '..', '..', 'out', 'cjk', 'NOVALANG.BIN')
    outj = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(path)), 'verify-glyphs.json')
    d, dirs = parse(path)
    print('NLNG v1, %d language block(s): %s' % (len(dirs), ', '.join('%s(%s,%d B)' % (x['code'], x['name'], x['size']) for x in dirs)))
    zh = [x for x in dirs if x['code'] == 'zh']
    if not zh: raise SystemExit('no zh block')
    blk = parse_block(d, zh[0]['off'], zh[0]['size'])
    print('zh block: %d strings, %d packs, %d text bytes' % (blk['nstr'], blk['npacks'], blk['textbytes']))
    # ---- text table -------------------------------------------------------------
    ids = [e[0] for e in blk['ents']]
    if ids != sorted(ids) or len(set(ids)) != len(ids): raise SystemExit('id table not sorted/unique')
    en = []
    for raw in open(os.path.join(HERE, 'lang', 'en.txt'), encoding='utf-8'):
        line = raw.rstrip('\n')
        if line and not line.startswith('#'): en.append(line.replace('\\n', '\n'))
    en_ids = {fnv(s): s for s in en}
    if len(en_ids) != len(en): raise SystemExit('duplicate English strings in en.txt')
    texts = {}
    for sid, off in blk['ents']:
        end = blk['pool'].find(b'\0', off)
        if end < 0: raise SystemExit('unterminated text at %d' % off)
        if sid not in en_ids: raise SystemExit('id %08x is not an English string (STALE?)' % sid)
        txt = blk['pool'][off:end].decode('utf-8')
        if fnv(en_ids[sid]) != sid: raise SystemExit('id mismatch')
        texts[en_ids[sid]] = txt
    zhlines = {}; key = None
    for raw in open(os.path.join(HERE, 'lang', 'zh.txt'), encoding='utf-8'):
        line = raw.rstrip('\n')
        if line.startswith('= ') or line.startswith('=? '):
            if key is None: raise SystemExit('zh.txt: translation without English line')
            zhlines[key] = line.split(' ', 1)[1]; key = None
        elif line and not line.startswith('#') and not line.startswith('@'): key = line
    missing = [k for k, v in zhlines.items() if texts.get(k) != v]
    if missing: raise SystemExit('zh.txt translations not in block or different: %r' % missing[:4])
    print('text table: %d/%d English strings translated; %d/%d zh.txt lines match; "Language" -> %r; "Interface" -> %r'
          % (len(texts), len(en), len(zhlines), len(zhlines), texts.get('Language'), texts.get('Interface')))
    # ---- glyph packs ------------------------------------------------------------
    sample = ['设', '置', '语', '言', '界', '面', '菜', '单', '样', '式', '辅', '助', '线', '强', '调', '色',
              '开', '关', '删', '除', '取', '消', '返', '回', '选', '择', '更', '改', '曝', '光', '对', '焦',
              '快', '门', '画', '质', '格', '式', '存', '储', '测', '白', '平', '衡', '感', '度', '确', '认', '滤', '镜']
    sample = list(dict.fromkeys(sample))
    sample_set = set(sample)
    total = diffs = rt_good = 0
    detail = []
    table = []
    for pi in range(blk['npacks']):
        if pi < len(FONTS):
            name, file, size = FONTS[pi]; s9 = False
        elif pi == len(FONTS):
            name, size, xscale, track16 = S9L; file = None; s9 = True
        else:
            continue
        pk = blk['packs'][pi]
        if pk['n'] == 0:
            print('%-5s  empty pack' % name); continue
        bad = 0; samples_ok = 0; sample_px = 0
        for j, cp in enumerate(pk['cps']):
            ch = chr(cp); g = pk['glyphs'][j]
            if not is_cjk(ch): raise SystemExit('non-CJK U+%04X in a zh glyph pack; reference rasteriser would not match' % cp)
            cov = decode(pk['data'], g['off'], g['w'], g['h']) if g['w'] and g['h'] else []
            # RLE round-trip: the stored bytes must be exactly the canonical encoder output for the coverage
            end = pk['glyphs'][j + 1]['off'] if j + 1 < len(pk['cps']) else pk['blobbytes']
            if bytes(rle(cov)) != pk['data'][g['off']:end]:
                bad += 1
                if bad <= 3: print('%s U+%04X RLE round-trip differs' % (name, cp))
            else: rt_good += 1
            ref = raster_s9(size, xscale, track16, ch) if s9 else raster_barlow(size, file, ch)
            got = (cov, g['bx'], g['by'], g['w'], g['h'], g['adv16'])
            total += 1
            if got != ref:
                diffs += 1; bad += 1
                if bad <= 5:
                    print('%s U+%04X %r MISMATCH got=%r ref=%r' % (name, cp, ch, got[:2] + got[2:], ref[:2] + ref[2:]))
            if ch in sample_set:
                samples_ok += (got == ref); sample_px = max(sample_px, len(cov))
        detail.append(dict(font=name, glyphs=pk['n'], blob=len(pk['data']), mismatches=bad))
        table.append((name, pk['n'], len(pk['data']), bad))
        print('%-5s  %3d glyphs  blob %6d B  mismatches %d' % (name, pk['n'], len(pk['data']), bad))
    # ---- sample table -----------------------------------------------------------
    print('\nsample (all packs that contain the character):')
    printed = 0
    for ch in sample:
        row = []
        for pi in range(blk['npacks']):
            pk = blk['packs'][pi]
            if pi >= len(FONTS) + 1 or pk['n'] == 0: continue
            try: j = pk['cps'].index(ord(ch))
            except ValueError: continue
            name = FONTS[pi][0] if pi < len(FONTS) else 'F_S9L'
            g = pk['glyphs'][j]; cov = decode(pk['data'], g['off'], g['w'], g['h']) if g['w'] and g['h'] else []
            ref = raster_s9(S9L[1], S9L[2], S9L[3], ch) if pi == len(FONTS) else raster_barlow(FONTS[pi][2], FONTS[pi][1], ch)
            ok = (cov, g['bx'], g['by'], g['w'], g['h'], g['adv16']) == ref
            row.append('%s%s(%dx%d,adv%d)' % (name, '=' if ok else '!', g['w'], g['h'], g['adv16']))
        if row:
            printed += 1
            print('  %s  %s' % (ch, '  '.join(row)))
    print('sample characters printed: %d' % printed)
    summary = dict(block=zh[0]['size'], strings=blk['nstr'], packs=detail, glyphs_total=total,
                   comparisons=total, mismatches=diffs, rle_roundtrip=rt_good, sample=sample, font=cjk_path())
    open(outj, 'w', encoding='utf-8').write(json.dumps(summary, ensure_ascii=False, indent=1) + '\n')
    print('\nTOTAL glyph comparisons %d, mismatches %d -> %s' % (total, diffs, 'ALL EQUAL' if diffs == 0 else 'FAILED'))
    print('RLE round-trip %d/%d bytes identical' % (rt_good, total))
    print('wrote %s' % outj)
    if diffs: sys.exit(1)

if __name__ == '__main__':
    main()
