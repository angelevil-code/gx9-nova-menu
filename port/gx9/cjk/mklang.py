#!/usr/bin/env python3
"""phase 4: lang/<code>.txt -> out/NOVALANG.BIN (one file, all languages; NOVA reads the directory and only the block of
the current language, src/i18n.c).

Source format (UTF-8, one file per language, see lang/README.txt):
    @code de            language code (i18n.c LANGS[]: it de fr es pt nl sv da nb fi pl cs hu ro tr ru uk el; this
                        GX9-port copy adds zh)
    @name Deutsch       native name            @status reviewed | needs-review | partial
    # comment
    English text exactly as in lang/en.txt ("\\n" = new line)
    = Übersetzung       (or "=? text": shipped, but listed as uncertain)
    @font F_ROW [F_XS ...]
                        the entries AFTER this line are drawn in these fonts only, until the next @font line;
                        an entry without any @font above it goes into every enabled font (F_XS, F_SM, F_MD,
                        F_LG, F_ROW -- the pre-@font behaviour, kept for the existing files).  F_MDB and F_XL
                        are never packed: i18n.c borrows the F_MD / F_LG pack for them, and F_S9L is the S9
                        menu face this page never draws.  A bare "@font" restores the default.
                        Why: a page draws each string in one font, so packing every translation into every
                        font costs 869 B per character (5 packs) instead of 116..296 B in the one that is
                        actually drawn (reports/cjk-perfont.md).
File layout (little endian): 'NLNG' u16 version 1, u16 count, count x {code[4], u32 offset, u32 size, name[32]} (44 bytes);
block: 'LBLK', u32 nstr, u32 npacks (8), u32 text bytes, nstr x {u32 id, u32 offset} sorted by id (id = FNV-1a of the
English UTF-8), texts (0-terminated, padded to 4), then per font of fontlib.TEXT_FONTS + F_S9L: u32 n, u32 blob bytes,
u16 cp[n] (sorted, padded to 4), glyph[n] (gfx glyph struct, 12 bytes), blob (4-bit RLE, padded to 4).
usage: python3 gen/mklang.py [out/NOVALANG.BIN]"""
import os, sys, struct, json
HERE = os.path.dirname(os.path.abspath(__file__)); MOD = os.path.abspath(HERE); sys.path.insert(0, HERE)
import fontlib
LANGS = ['it', 'de', 'fr', 'es', 'pt', 'nl', 'sv', 'da', 'nb', 'fi', 'pl', 'cs', 'hu', 'ro', 'tr', 'ru', 'uk', 'el', 'zh']
# i18n_pack.c:36: the whole card file is read into a 64 KiB .bss buffer in ONE p_fread and a block bigger than
# that is REJECTED outright (r = -4, the UI then stays English).  A pack that cannot load is worse than no pack,
# so mklang exits non-zero instead of quietly writing one.
LANG_MAX = 64 * 1024
FONT_NAMES = [n for n, _, _ in fontlib.TEXT_FONTS] + ['F_S9L']      # order of the glyph packs in the block
# fonts no pack is ever built for: i18n.c borrows F_MD for F_MDB and F_LG for F_XL (same glyphs, no second copy);
# F_S9L is the S9 menu face, which this page never draws (it is also the most expensive pack, ~339 B/glyph).
NO_PACK = {'F_MDB': 'i18n.c borrows the F_MD pack for it', 'F_XL': 'i18n.c borrows the F_LG pack for it',
           'F_S9L': 'the S9 menu face -- this page never draws it'}
ENABLED = [n for n in FONT_NAMES if n not in NO_PACK]              # what an entry without @font goes into
def fnv(b):
    h = 0x811c9dc5
    for c in b: h = ((h ^ c) * 0x01000193) & 0xffffffff
    return h
def unesc(s): return s.replace('\\n', '\n').replace('\\\\', '\\')
def parse(path):
    """meta, tr, unsure -- tr maps the English line to (translation, font set or None).

    The font set is the active @font line (a frozenset of names) or None for "no @font above this entry",
    which keeps the pre-@font behaviour: the entry is drawn in every ENABLED font.  The set is captured on
    the English line, so a @font line never changes the entry it sits inside."""
    meta, tr, unsure, key = {}, {}, [], None
    fonts = key_fonts = None
    for lineno, raw in enumerate(open(path, encoding='utf-8'), 1):
        line = raw.rstrip('\n')
        if not line.strip(): key = None; continue
        if line.startswith('#'): continue
        if line.startswith('@'):
            k, _, v = line[1:].partition(' ')
            if k == 'font':
                names = v.split()
                if not names: fonts = None; continue                 # bare @font -> back to all enabled fonts
                bad = [n for n in names if n not in ENABLED]
                if bad:
                    sys.exit('%s:%d: @font %s -- unknown, or never packed on this page (%s)' % (
                        path, lineno, ' '.join(bad), ', '.join('%s: %s' % kv for kv in NO_PACK.items())))
                fonts = frozenset(names); continue
            meta[k] = v.strip(); continue
        if line.startswith('= ') or line.startswith('=? '):
            if key is None: sys.exit('%s:%d: translation without English line: %r' % (path, lineno, line))
            t = unesc(line.split(' ', 1)[1])
            if t: tr[key] = (t, key_fonts)
            if line.startswith('=?'): unsure.append(key)
            key = None; continue
        key = unesc(line); key_fonts = fonts
    return meta, tr, unsure
def english():
    out = []; key = None
    for line in open(os.path.join(MOD, 'lang', 'en.txt'), encoding='utf-8'):
        line = line.rstrip('\n')
        if line and not line.startswith('#'): out.append(unesc(line))
    return out
def pad4(b): return b + b'\0' * ((-len(b)) % 4)
def main():
    allow = '--allow-oversize' in sys.argv          # measurement only: never ship a pack over LANG_MAX
    rest = [a for a in sys.argv[1:] if not a.startswith('--')]
    out = rest[0] if rest else os.path.join(MOD, 'out', 'NOVALANG.BIN')
    res = json.load(open(os.path.join(HERE, 'resident.json'), encoding='utf-8'))        # written by mkassets.py
    EN = english(); ens = set(EN); blocks = []
    fonts = [(n, 'barlow', f, sz) for n, f, sz in fontlib.TEXT_FONTS] + [('F_S9L', 's9', fontlib.S9L, 0)]
    for code in LANGS:
        p = os.path.join(MOD, 'lang', code + '.txt')
        if not os.path.exists(p): continue
        meta, tr, unsure = parse(p)
        if meta.get('code') != code: sys.exit('%s: @code %r' % (p, meta.get('code')))
        stale = [k for k in tr if k not in ens]
        ents = sorted((fnv(k.encode()), v.encode()) for k, (v, _) in tr.items() if k in ens)
        ids = [e[0] for e in ents]
        if len(set(ids)) != len(ids): sys.exit('id collision in ' + code)
        text = bytearray(); table = bytearray()
        for h, v in ents: table += struct.pack('<II', h, len(text)); text += v + b'\0'
        # Per-font glyphs (the point of @font): a font carries only the characters of the strings that are
        # DRAWN in it.  Each entry names the fonts it is drawn in; an entry without a @font line keeps the
        # old behaviour and contributes to every enabled font.  STALE entries are skipped -- they are not
        # in the text table, so their glyphs would never be reachable from tr().
        drawn = {n: set() for n in ENABLED}
        for k, (v, fs) in tr.items():
            if k not in ens: continue
            for n in (fs or ENABLED): drawn[n].update(c for c in v if ord(c) >= 0x100)
        # T141: @name is checked by i18n.c can_draw() against the F_ROW pack (the native Language-row name
        # "简体中文"), so those glyphs go to F_ROW even though no translation draws them.
        drawn['F_ROW'].update(c for c in meta.get('name', '') if ord(c) >= 0x100)
        packs = bytearray(); extra = {}
        for name, kind, f, sz in fonts:
            need = sorted(c for c in drawn.get(name, ()) if c not in res[name])
            if name in NO_PACK: need = []       # no pack of its own: i18n.c borrows F_MD / F_LG for it
            gl = bytearray(); blob = bytearray(); cps = []
            for c in need:
                if kind == 'barlow': cov, bx, by, w, h, adv = fontlib.barlow_glyph(f, sz, c)
                else: cov, bx, by, w, h, adv = fontlib.s9_glyph(f[1], f[2], f[3], f[4], c)
                off = len(blob); blob += fontlib.rle(cov) if cov else b''
                gl += struct.pack('<IbbBBHxx', off, bx, by, w, h, adv); cps.append(ord(c))
            packs += struct.pack('<II', len(cps), len(blob)) + pad4(struct.pack('<%dH' % len(cps), *cps)) + bytes(gl) + pad4(bytes(blob))
            if cps: extra[name] = len(cps)
        blk = b'LBLK' + struct.pack('<III', len(ents), len(fonts), len(text)) + bytes(table) + pad4(bytes(text)) + bytes(packs)
        blocks.append((code, meta.get('name', code), blk))
        print('%-3s %-12s %-13s %4d / %d strings (%3d%%)  block %6d B  glyph packs %s%s%s' % (code, meta.get('name', ''), meta.get('status', '?'), len(ents), len(EN),
              100 * len(ents) // len(EN), len(blk), extra or '-', ('  uncertain %d' % len(unsure)) if unsure else '', ('  STALE %d (English changed): %s' % (len(stale), stale[:3])) if stale else ''))
    hdr = b'NLNG' + struct.pack('<HH', 1, len(blocks)); off = len(hdr) + 44 * len(blocks); d = bytearray(); data = bytearray()
    for code, name, blk in blocks:
        d += code.encode().ljust(4, b'\0') + struct.pack('<II', off + len(data), len(blk)) + name.encode()[:31].ljust(32, b'\0'); data += pad4(blk)
    blob = bytes(hdr) + bytes(d) + bytes(data)
    # T141: the block has to fit i18n_pack.c's fixed 64 KiB buffer (LANG_MAX).  A bigger block is rejected as a
    # whole (r = -4) and the UI stays English, so never write one; --allow-oversize only exists to measure how
    # far a wrong assignment is over (reports/cjk-perfont.md).
    big = max(len(b) for _, _, b in blocks) if blocks else 0
    worst = max(blocks, key=lambda b: len(b[2]))[0] if blocks else '-'
    fits = big <= LANG_MAX
    print('%s: LANG_MAX %d B (i18n_pack.c:36), largest block %s %d B: %s' % (
        out, LANG_MAX, worst, big, ('fits (%d B spare)' % (LANG_MAX - big)) if fits else ('OVER by %d B' % (big - LANG_MAX))))
    if not fits and not allow:
        print('%s: NOT WRITTEN -- i18n_pack.c rejects it (r = -4) and the UI would stay English; restore the backup' % out)
        return 3
    open(out, 'wb').write(blob); print('%s: %d languages, %d bytes' % (out, len(blocks), len(blob)))
    # rc1: every block must fit the free RAM of the SD-boot payloads (i18n.c arena: 64-aligned _end .. 0x90a800, the journal)
    for sym in ('out/nova_payload.sym', 'out/v13/nova_payload.sym'):
        sp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), sym)
        if not os.path.exists(sp): continue
        end = [int(l.split()[0], 16) for l in open(sp) if l.rstrip().endswith(' _end')]
        if not end: continue
        arena = 0x90a800 - ((end[0] + 63) & ~63)
        worst = max(blocks, key=lambda b: len(b[2]))
        print('%s: arena %d B, largest block %s %d B: %s' % (sym, arena, worst[0], big, 'fits (%d B spare)' % (arena - big) if big <= arena else 'DOES NOT FIT'))
if __name__ == '__main__': sys.exit(main())
