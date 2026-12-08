#!/usr/bin/env python3
"""ui_oracle.py -- independent host-side oracle for the NOVA-UI page.

It re-implements, in Python and from the SOURCE DATA (not from the payload), the exact pixel
composition the payload performs:

  * the five upstream fonts are decoded straight out of repo/developer/src/assets.c
    (glyph table / code-point map / kerning table / 4-bit RLE blob / font metrics), and
  * the page is composed with a line-by-line port of the gfx.c primitives the payload calls:
    g_fill (gfx.c:45), g_rrect (gfx.c:69-108), g_rframe (gfx.c:109), g_textb/g_textb_c/
    g_textb_r/g_textb_fit/g_text_w (gfx.c:157-226), g_icon (gfx.c:228-233), g_upper (gfx.c:199-223),
  * the page layout mirrors port/gx9/nova_ui/ui.c (which mirrors menu.c:28-40 / 917-965 and
    ui.c:99-185 of upstream NOVA).

The point is that the oracle shares NO code with the payload: the payload runs as the real ARM
binary under unicorn, and every one of the 720x480 pixels is compared against this render.
The font numbers are parsed from the upstream C source, so a wrong glyph/advance in the binary
cannot be "agreed with" here.

Only the handful of primitives the page actually uses are ported.  Everything is integer
arithmetic identical to gfx.c (mul8 with *257, 4x4 supersampled corners, the RLE run decoder,
the (pen+8)>>4 pen rounding, kerning by previous glyph index).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ASSETS_C = ROOT / "repo" / "developer" / "src" / "assets.c"
ASSETS_H = ROOT / "repo" / "developer" / "src" / "assets.h"

SCR_W, SCR_H = 720, 480


# --------------------------------------------------------------------------- C source parsing
def _array_body(src: str, header_re: str) -> str:
    m = re.search(header_re, src)
    if not m:
        raise SystemExit("oracle: array not found: " + header_re)
    start = m.end()
    end = src.index("};", start)
    return src[start:end]


def _ints(body: str) -> list[int]:
    return [int(x) for x in re.findall(r"-?\d+", body)]


def _tuples(body: str):
    return [[int(x) for x in t.split(",")] for t in re.findall(r"\{([^{}]*)\}", body)]


class Font:
    def __init__(self, name: str, glyphs, cp, kern, ks, n, height, ascent):
        self.name, self.g, self.cp, self.k, self.ks = name, glyphs, cp, kern, ks
        self.n, self.height, self.ascent = n, height, ascent

    def find(self, cp: int) -> int:
        # gfx.c:114-119
        if 0 <= cp - 32 < self.n and self.cp[cp - 32] == cp:
            return cp - 32
        for i in range(self.n):
            if self.cp[i] == cp:
                return i
        return -1

    def qmark(self) -> int:
        for i in range(self.n):
            if self.cp[i] == ord("?"):
                return i
        return 0

    def kern(self, a: int, b: int) -> int:
        # gfx.c:135-140
        if a < 0 or b < 0:
            return 0
        for i in range(self.ks[a], self.ks[a + 1]):
            if self.k[i][1] == b:
                return self.k[i][2]
        return 0


def load_data(assets_c: Path = ASSETS_C, assets_h: Path = ASSETS_H):
    src = assets_c.read_text(encoding="utf-8", errors="replace")
    blob = bytes(_ints(_array_body(src, r"const unsigned char asset_blob\[\]=\{")))
    fonts = {}
    for name in ("F_XS", "F_SM", "F_ROW", "F_MDB", "F_LG"):
        g = _tuples(_array_body(src, r"static const glyph %s_g\[\]=\{" % name))
        cp = _ints(_array_body(src, r"static const unsigned short %s_cp\[\]=\{" % name))
        k = _tuples(_array_body(src, r"static const kern %s_k\[\]=\{" % name))
        ks = _ints(_array_body(src, r"static const unsigned short %s_ks\[\]=\{" % name))
        # const font F_X={F_X_g,F_X_cp,139,16,13,F_X_k,F_X_ks,F_X_cc,F_X_cm,165};
        m = re.search(r"const font %s=\{[^}]*\}" % name, src)
        nums = [int(x) for x in re.findall(r",(\d+)", m.group(0))]
        n, height, ascent = nums[0], nums[1], nums[2]
        fonts[name] = Font(name, g, cp, k, ks, n, height, ascent)
    icons = _tuples(_array_body(src, r"const icon icons_M\[\]=\{"))
    hsrc = assets_h.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"enum \{ IC_PALETTE,(.*?)IC_COUNT \};", hsrc, re.S)
    names = ["IC_PALETTE"] + [x.strip() for x in m.group(1).split(",") if x.strip()]
    icon_id = {nm: i for i, nm in enumerate(names)}
    return {"blob": blob, "fonts": fonts, "icons": icons, "icon_id": icon_id}


# --------------------------------------------------------------------------- gfx.c primitives
def mul8(v: int, a: int) -> int:
    # gfx.c:27
    return (v * a * 257 + 32768) >> 16


class Canvas:
    """720x480 0xAARRGGBB raster + the exact gfx.c compositor."""

    def __init__(self, data, bg=0):
        self.data = data
        self.px = [bg] * (SCR_W * SCR_H)
        self.text_calls = 0
        self.glyph_draws = 0
        self.blob = data["blob"]

    # gfx.c:29-41 blend(): note the a>=255 shortcut writes c|0xff000000
    @staticmethod
    def blend(d: int, c: int, a: int) -> int:
        a = mul8(a, c >> 24)
        if a == 0:
            return d
        if a >= 255:
            return c | 0xFF000000
        o = d
        ia = 255 - a
        r = mul8((c >> 16) & 255, a) + mul8((o >> 16) & 255, ia)
        g = mul8((c >> 8) & 255, a) + mul8((o >> 8) & 255, ia)
        b = mul8(c & 255, a) + mul8(o & 255, ia)
        oa = a + mul8(o >> 24, ia)
        return ((oa & 0xFF) << 24) | ((r & 0xFF) << 16) | ((g & 0xFF) << 8) | (b & 0xFF)

    def put(self, x, y, c, a=255):
        if 0 <= x < SCR_W and 0 <= y < SCR_H:
            i = y * SCR_W + x
            self.px[i] = self.blend(self.px[i], c, a)

    # gfx.c:45-51 g_fill
    def fill(self, x, y, w, h, c):
        x1, y1 = x + w, y + h
        x = max(x, 0); y = max(y, 0); x1 = min(x1, SCR_W); y1 = min(y1, SCR_H)
        if (c >> 24) == 255:
            for j in range(y, y1):
                row = j * SCR_W
                for i in range(x, x1):
                    self.px[row + i] = c
        elif c >> 24:
            for j in range(y, y1):
                row = j * SCR_W
                for i in range(x, x1):
                    self.px[row + i] = self.blend(self.px[row + i], c, 255)

    # gfx.c:69-75 corner_cov
    @staticmethod
    def corner_cov(px, py, r):
        n = 0
        rr = r * 8
        rr *= rr
        for sy in range(4):
            for sx in range(4):
                X = px * 8 + sx * 2 + 1
                Y = py * 8 + sy * 2 + 1
                if X * X + Y * Y <= rr:
                    n += 1
        return n * 255 // 16

    # gfx.c:76-107 rrect_cov, clipped to the whole screen (the payload's per-band clip gives the
    # same pixels once the 10 bands are stitched: each band only draws its own rows).
    def _rrect_cov(self, x, y, w, h, r, c, inner_r, t):
        if w <= 0 or h <= 0:
            return
        if r * 2 > w: r = w // 2
        if r * 2 > h: r = h // 2
        ja, jb = max(0, -y), min(h, SCR_H - y)
        for j in range(ja, jb):
            yy = y + j
            row = yy * SCR_W
            if j < r:
                dy = r - 1 - j
            elif j >= h - r:
                dy = j - (h - r)
            else:
                dy = -1
            if not t:
                e = r if dy >= 0 else 0
                a0, a1 = max(x + e, 0), min(x + w - e, SCR_W)
                if (c >> 24) == 255:
                    for xx in range(a0, a1):
                        self.px[row + xx] = c
                else:
                    for xx in range(a0, a1):
                        self.px[row + xx] = self.blend(self.px[row + xx], c, 255)
                for i in range(e):
                    a = self.corner_cov(r - 1 - i, dy, r)
                    if not a:
                        continue
                    xl, xr = x + i, x + w - 1 - i
                    if 0 <= xl < SCR_W:
                        self.px[row + xl] = self.blend(self.px[row + xl], c, a)
                    if 0 <= xr < SCR_W and xr != xl:
                        self.px[row + xr] = self.blend(self.px[row + xr], c, a)
                continue
            for i in range(w):
                xx = x + i
                if not (0 <= xx < SCR_W):
                    continue
                if i < r:
                    dx = r - 1 - i
                elif i >= w - r:
                    dx = i - (w - r)
                else:
                    dx = -1
                a = 255
                if dx >= 0 and dy >= 0:
                    a = self.corner_cov(dx, dy, r)
                ii, jj, iw, ih = i - t, j - t, w - 2 * t, h - 2 * t
                ia = 0
                if 0 <= ii < iw and 0 <= jj < ih:
                    ir = inner_r
                    if ii < ir:
                        ddx = ir - 1 - ii
                    elif ii >= iw - ir:
                        ddx = ii - (iw - ir)
                    else:
                        ddx = -1
                    if jj < ir:
                        ddy = ir - 1 - jj
                    elif jj >= ih - ir:
                        ddy = jj - (ih - ir)
                    else:
                        ddy = -1
                    ia = self.corner_cov(ddx, ddy, ir) if (ddx >= 0 and ddy >= 0) else 255
                a = a - ia if a > ia else 0
                if a:
                    self.px[row + xx] = self.blend(self.px[row + xx], c, a)

    # gfx.c:108-109
    def rrect(self, x, y, w, h, r, c):
        self._rrect_cov(x, y, w, h, r, c, 0, 0)

    def rframe(self, x, y, w, h, r, t, c):
        self._rrect_cov(x, y, w, h, r, c, r - t if r > t else 0, t)

    # gfx.c:141-156 glyph_draw
    def glyph_draw(self, f: Font, g, x, ytop, c):
        off, bx, by, w, h, adv = g
        if not w:
            return
        gx, gy = x + bx, ytop + by
        if gy >= SCR_H or gy + h <= 0 or gx >= SCR_W or gx + w <= 0:
            return
        p = off
        col = row = 0
        blob = self.blob
        while row < h:
            b = blob[p]; p += 1
            if b & 0x80:
                run, val = (b & 0x7F) + 1, 0
            else:
                run, val = (b >> 4) + 1, b & 15
            if not val:
                col += run
                while col >= w:
                    col -= w
                    row += 1
                continue
            yy = gy + row
            while run:
                run -= 1
                if 0 <= yy < SCR_H and 0 <= gx + col < SCR_W:
                    self.put(gx + col, yy, c, val * 17)
                col += 1
                if col == w:
                    col = 0
                    row += 1
                    yy = gy + row
        self.glyph_draws += 1

    # gfx.c:157-176 text16
    def text16(self, f: Font, x, ytop, s, c, track, draw):
        pen, prev, any_ = x * 16, -1, False
        for ch in s:
            cp = ord(ch)
            gi = f.find(cp)
            if gi < 0:
                gi = f.qmark()
            g = f.g[gi]
            if any_:
                pen += f.kern(prev, gi)
            if draw:
                self.glyph_draw(f, g, (pen + 8) >> 4, ytop, c)
            pen += g[5] + track
            prev, any_ = gi, True
        if any_:
            pen -= track
        return (pen - x * 16 + 8) >> 4

    # gfx.c:177-226 text API
    def text_w(self, f, s, track=0):
        return self.text16(f, 0, 0, s, 0, track, 0)

    def textb(self, f, x, y, s, c, track=0):
        self.text_calls += 1
        return self.text16(f, x, y - f.ascent, s, c, track, 1)

    def textb_c(self, f, xc, y, s, c, track=0):
        w = self.text_w(f, s, track)
        self.text_calls += 1
        self.text16(f, xc - w // 2, y - f.ascent, s, c, track, 1)
        return w

    def textb_r(self, f, xr, y, s, c, track=0):
        w = self.text_w(f, s, track)
        self.text_calls += 1
        self.text16(f, xr - w, y - f.ascent, s, c, track, 1)
        return w

    def textb_fit(self, f, x, y, s, c, track, maxw):
        t = self._fit(f, s, track, maxw)
        self.text_calls += 1
        return self.text16(f, x, y - f.ascent, t, c, track, 1)

    def textb_cfit(self, f, xc, y, s, c, track, maxw):
        t = self._fit(f, s, track, maxw)
        w = self.text16(f, 0, 0, t, 0, track, 0)
        self.text_calls += 1
        self.text16(f, xc - w // 2, y - f.ascent, t, c, track, 1)
        return w

    # gfx.c:187-198 fit()
    def _fit(self, f, s, track, maxw, n=128):
        if self.text_w(f, s) <= maxw:
            return s
        k = 0
        buf = ""
        while k < len(s) and k < n - 5:
            buf += s[k]; k += 1
        while True:
            while k > 0 and buf[k - 1] == " ":
                k -= 1
                buf = buf[:-1]
            cand = buf[:k] + "\u2026"
            if k == 0 or self.text_w(f, cand) <= maxw:
                return cand
            k -= 1
            buf = buf[:k]

    # gfx.c:216-223 g_upper (ASCII path; this page has no accented text)
    @staticmethod
    def upper(s):
        out = []
        for ch in s:
            o = ord(ch)
            if 97 <= o <= 122:
                o -= 32
            out.append(chr(o))
        return "".join(out)

    # gfx.c:228-233 g_icon
    def icon(self, icon_id, x, y, c):
        off, w, h = self.data["icons"][icon_id]
        stride = (w + 1) // 2
        blob = self.data["blob"]
        for j in range(h):
            yy = y + j
            if not (0 <= yy < SCR_H):
                continue
            for i in range(w):
                xx = x + i
                b = blob[off + j * stride + (i >> 1)]
                a = (b & 15) if (i & 1) else (b >> 4)
                if a and 0 <= xx < SCR_W:
                    self.put(xx, yy, c, a * 17)


# --------------------------------------------------------------------------- the page (ui.c)
U_BG = 0xFF101013
U_RAIL = 0xFF18181C
U_ROW = 0xFF1E1E23
U_ROW_SEL = 0xFF303038
U_TEXT = 0xFFF2F2F5
U_DIM = 0xFF9696A0
U_ACCENT = 0xFFFFC400
U_LINE = 0xFF3A3A42

LIST_X, LIST_W, LIST_Y, ROW_H = 12, 468, 86, 86
PV_X, PV_Y, PV_W, PV_H = 492, 86, 216, 352
HINTS_BASE = 467
PAGE_TITLE = "Interface"
PAGE_CLOCK = "21:07"
SEL = 0

# pages.c:227-233 item data, i18n.c:24-33 English language names (no glyph packs here).
LANGS = ["Auto (camera)", "English", "Italian", "German", "French", "Spanish", "Portuguese",
         "Dutch", "Swedish", "Danish", "Norwegian", "Finnish", "Polish", "Czech", "Hungarian",
         "Romanian", "Turkish", "Russian", "Ukrainian", "Greek"]
MSTYLE = ["NOVA", "Lumix S9"]
ONOFF2 = ["OFF", "ON"]
THEMES = ["Lumix yellow", "Leica red", "Teal", "Mono"]
ITEMS = [
    {"label": "Language", "icon": "IC_APPS", "choices": LANGS, "cur": 1,
     "help": "Auto follows the camera's language. Translations come from NOVALANG.BIN on the card; without it NOVA stays in English"},
    {"label": "Menu style", "icon": "IC_APPS", "choices": MSTYLE, "cur": 0,
     "help": "Lumix S9: a short MENU press opens one S9-style menu for camera settings and NOVA; holding MENU still opens this NOVA menu"},
    {"label": "S9 menu guide line", "icon": "IC_INFO", "choices": ONOFF2, "cur": 1,
     "help": "Soft keys at the bottom of the S9 menu (off = exact S9 row pitch)"},
    {"label": "Accent colour", "icon": "IC_PALETTE", "choices": THEMES, "cur": 0, "help": None},
]


def item_value(it):
    return it["choices"][it["cur"]]


TW = [
    ("F_LG", PAGE_TITLE), ("F_XS", "NOVA"), ("F_MDB", PAGE_CLOCK),
    ("F_ROW", "Language"), ("F_ROW", "Menu style"), ("F_ROW", "S9 menu guide line"),
    ("F_ROW", "Accent colour"),
    ("F_MDB", "English"), ("F_MDB", "NOVA"), ("F_MDB", "ON"), ("F_MDB", "Lumix yellow"),
    ("F_LG", "English"),
    ("F_SM", "Auto (camera)"), ("F_SM", "English"), ("F_SM", "Italian"), ("F_SM", "German"),
    ("F_SM", "French"),
    ("F_SM", ITEMS[0]["help"]), ("F_XS", "LANGUAGE"),
    ("F_XS", "<>"), ("F_XS", "^v"), ("F_XS", "SET"), ("F_XS", "Fn2"), ("F_XS", "DISP"),
    ("F_SM", "Select"), ("F_SM", "Change"), ("F_SM", "Set"), ("F_SM", "Back"), ("F_SM", "Peek"),
]


class Page(Canvas):
    def chev(self, x, cy, c):
        self.fill(x, cy - 8, 2, 5, c)
        self.fill(x + 2, cy - 3, 2, 6, c)
        self.fill(x, cy + 3, 2, 5, c)

    def wrap_c(self, f, s, x, y, w, lh, c, maxlines):
        line, n, lines = "", 0, 0
        while s and lines < maxlines:
            e = s.find(" ")
            word = s if e < 0 else s[:e]
            t = (line + " " + word) if n else word
            if n and self.text_w(f, t) > w:
                if lines == maxlines - 1:
                    self.textb_cfit(f, x + w // 2, y + lines * lh, t[:94], c, 0, w)
                    return lines + 1
                self.textb_c(f, x + w // 2, y + lines * lh, line[:94], c, 0)
                lines += 1
                n = 0
                continue
            line = t[:94]; n = len(line)
            s = s[e + 1:] if e >= 0 else ""
        if n and lines < maxlines:
            self.textb_cfit(f, x + w // 2, y + lines * lh, line[:94], c, 0, w)
            lines += 1
        return lines

    def caption(self, cx, y, s, maxw):
        b = self.upper(s)
        tr = 48
        while tr > 0 and self.textb_w(b, tr) > maxw:
            tr -= 8
        self.textb_cfit(TR["F_XS"], cx, y, b, U_DIM, tr, maxw)

    def textb_w(self, s, track):
        return self.text_w(TR["F_XS"], s, track)

    def top_bar(self):
        x = 24
        w = self.textb(TR["F_XS"], x, 30, "NOVA", U_DIM, 40)
        x2 = x + w + 12
        self.fill(x2, 20, 1, 16, U_LINE)
        self.textb_fit(TR["F_LG"], x2 + 25, 42, PAGE_TITLE, U_TEXT, 0, 424 - (x2 + 25))
        self.textb_r(TR["F_MDB"], 696, 25, PAGE_CLOCK, U_TEXT, 0)

    def row(self, i):
        it = ITEMS[i]
        y = LIST_Y + i * ROW_H
        cy = y + ROW_H // 2
        base = cy + 8
        if i:
            self.fill(LIST_X + 20, y, LIST_W - 40, 1, U_LINE)
        if i == SEL:
            self.rrect(LIST_X, y + 2, LIST_W, ROW_H - 4, 12, U_ROW_SEL)
            self.rrect(LIST_X, y + 12, 3, ROW_H - 24, 1, U_ACCENT)
        self.textb(TR["F_ROW"], LIST_X + 20, base, it["label"], U_TEXT if i == SEL else U_DIM, 0)
        self.textb_r(TR["F_MDB"], LIST_X + LIST_W - 34, base, item_value(it),
                     U_ACCENT if i == SEL else U_DIM, 0)
        self.chev(LIST_X + LIST_W - 20, cy, U_ACCENT if i == SEL else U_DIM)

    def preview(self):
        it = ITEMS[SEL]
        cx = PV_X + PV_W // 2
        self.rrect(PV_X, PV_Y, PV_W, PV_H, 16, U_ROW)
        self.icon(self.data["icon_id"][it["icon"]], cx - 14, PV_Y + 44, U_ACCENT)
        self.textb_c(TR["F_LG"], cx, PV_Y + 112, item_value(it), U_TEXT, 0)
        hy = PV_Y + 146
        cur = it["cur"]
        first = cur - 2
        if len(it["choices"]) > 5 and first > len(it["choices"]) - 5:
            first = len(it["choices"]) - 5
        if first < 0:
            first = 0
        for k in range(5):
            if first + k >= len(it["choices"]):
                break
            self.textb_cfit(TR["F_SM"], cx, hy + k * 22, it["choices"][first + k],
                            U_ACCENT if first + k == cur else U_DIM, 0, PV_W - 28)
        hy += 5 * 22 + 8
        lines = (PV_Y + PV_H - 34 - hy) // 22
        lines = min(lines, 6)
        if lines > 0 and it["help"]:
            self.wrap_c(TR["F_SM"], it["help"], PV_X + 14, hy + 6, PV_W - 28, 22, U_DIM, lines)
        self.caption(cx, PV_Y + PV_H - 14, it["label"], PV_W - 16)

    def hints(self):
        K = ["<>", "^v", "SET", "Fn2", "DISP"]
        L = ["Select", "Change", "Set", "Back", "Peek"]

        def kw(k):
            arrow = k[0] in "<^>v" and (len(k) == 1 or k[1] in ">v")
            if arrow:
                return 34 if len(k) > 1 else 22
            return self.textb_w(k, 16) + 14

        need = sum(kw(K[i]) + 8 + self.text_w(TR["F_SM"], L[i]) for i in range(5))
        gap, room = 22, SCR_W - 48 - need
        if room < gap * 4:
            gap = room // 4
        if gap < 8:
            gap = 8
        x = 24
        for i in range(5):
            w = kw(K[i])
            self.rframe(x, HINTS_BASE - 15, w, 20, 6, 1, U_LINE)
            self.textb(TR["F_XS"], x + 7, HINTS_BASE - 1, K[i], U_DIM, 16)
            x += w + 8
            x += self.textb(TR["F_SM"], x, HINTS_BASE - 1, L[i], U_DIM, 0)
            x += gap

    def draw(self):
        self.fill(0, 0, SCR_W, SCR_H, U_BG)
        self.top_bar()
        for i in range(len(ITEMS)):
            self.row(i)
        self.preview()
        self.hints()


TR: dict[str, Font] = {}


def render_page(data) -> tuple[list[int], dict]:
    """The expected 0xAARRGGBB frame, plus counters used by the test."""
    global TR
    TR = data["fonts"]
    page = Page(data)
    page.draw()
    widths = sum(page.text_w(TR[f], s) for (f, s) in TW)
    info = {"text_calls": page.text_calls, "glyph_draws": page.glyph_draws,
            "text_widths": widths, "tw_table": TW}
    return page.px, info


# --------------------------------------------------------------------------- OSD conversion
def osd_frame(px) -> list[int]:
    """gfx.c:362-374 g_present: v = (c << 8) | a; every page pixel is opaque (a=255)."""
    return [(((c << 8) & 0xFFFFFFFF) | (c >> 24)) & 0xFFFFFFFF for c in px]


def band_hashes(px, band_h=48):
    """gfx.c:361 g_band_hash over the internal 0xAARRGGBB band words."""
    out = []
    for b in range(SCR_H // band_h):
        h = 0x811C9DC5
        for i in range(b * band_h * SCR_W, (b + 1) * band_h * SCR_W):
            h = ((h ^ px[i]) * 0x01000193 + (h >> 15)) & 0xFFFFFFFF
        out.append(h)
    return out


if __name__ == "__main__":
    d = load_data()
    for n, f in d["fonts"].items():
        print(n, "n=%d h=%d asc=%d" % (f.n, f.height, f.ascent))
    print("blob", len(d["blob"]), "icons", len(d["icons"]), "IC_CROP_FREE", d["icon_id"]["IC_CROP_FREE"])
    px, info = render_page(d)
    print("text_calls", info["text_calls"], "glyph_draws", info["glyph_draws"], "tw", info["text_widths"])
    hs = band_hashes(px)
    print("band hashes", " ".join("%08X" % h for h in hs))
