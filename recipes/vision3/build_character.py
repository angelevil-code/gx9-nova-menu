#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_character.py -- v2: 引擎基底 + 角色层（character layer）

    python recipes/vision3/build_character.py [--raw-dir DIR] [--only ID[,ID]]

v1 (`build_vision3.py`) 是纯引擎输出；实测六支彩色 look 两两只差 1.1–4.6/255，相机上换卡看不出来。
v2 在**引擎 33³ 输出之后**加一层温和的、有公开描述依据的角色补偿（对比 / 饱和 / 白平衡 /
分离调色 / 提黑），每个维度都在 ±15% 以内，让 8 支两两节点距离 ≥ 8/255。

基底仍然是 `spectral_film_lut`（MIT）对 Kodak 公开数据手册的模拟；角色层是我们加的，
`说明.txt` 与 `NOTES.md` 里逐条写明「engine base + character layer」，不假装纯引擎。

输出：recipes/vision3/v2/<id>/{NOVALUT.BIN, <id>.cube, 说明.txt, preview.png, meta.json}
      recipes/vision3/metrics-v2.json / pairwise-v2.tsv / contact-sheet-v2.png
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SIZE = 33
OUT = HERE / "v2"

ENGINE = dict(mode="full", input_colorspace="sRGB", output_gamut="Rec. 709",
              gamma_func="sRGB", exp_kelvin=6500, projector_kelvin=6500,
              dye_inhibition=0.5, color_masking=0.5, inversion=True, inversion_gamma=3.0,
              push_pull=0.0, white_clip=True)

# ---------------------------------------------------------------------------------------------
# 角色层：每支一组参数（全部 <= ±15%），依据写在 why 里（公开产品描述 / 公认的胶片性格）
# ---------------------------------------------------------------------------------------------
CHARACTER = {
    "portra-400": dict(
        module="KODAK_PORTRA_400", name="Kodak Portra 400", manuf="Kodak", year=2010, iso=400,
        medium="photo (C-41)", dm="status M", kind="color", group="经典胶片",
        title="Kodak Portra 400 + character layer - warm portrait",
        zh="暖皮、低对比、阴影微品红：Portra 400 的招牌人像感。",
        ops=[("wb", (1.005, 1.000, 0.990)), ("curve", -0.07), ("sat", 0.94),
             ("split", (2, -1, 4), (3, 1, -3), 1.6), ("rolloff", 0.02)],
        why="Kodak 对 Portra 400 的公开描述是 natural skin tones / warm（自然肤色、暖）；"
            "评测共识是四支里最低反差、饱和度克制。→ 轻微暖 + 低对比(-0.07) + 降饱和(0.94) + "
            "阴影微品红(+2,-1,+4)/1000。"),
    "portra-800": dict(
        module="KODAK_PORTRA_800", name="Kodak Portra 800", manuf="Kodak", year=1998, iso=800,
        medium="photo (C-41)", dm="status M", kind="color", group="经典胶片",
        title="Kodak Portra 800 + character layer - warmer high speed portrait",
        zh="比 400 更暖、对比略高，高感光度人像的「厚」感。",
        ops=[("wb", (1.018, 1.000, 0.978)), ("curve", 0.02), ("sat", 1.00),
             ("split", (3, 0, -2), (1, 0, 0), 1.6), ("rolloff", 0.02)],
        why="Kodak 的 Portra 800 是 800 度人像片，公开描述强调低光可用、比 400 更暖；"
            "高感片扫描后对比与颗粒观感更「厚」。→ 比 400 再暖一点(1.018/0.978) + 对比回到中性(+0.02)、"
            "饱和度不降(1.00) + 暖阴影(+3,0,-2)/1000。"),
    "ultramax-400": dict(
        module="KODAK_ULTRAMAX_400", name="Kodak Ultramax 400", manuf="Kodak", year=2007, iso=400,
        medium="photo (C-41)", dm="status M", kind="color", group="经典胶片",
        title="Kodak Ultramax 400 + character layer - punchy consumer",
        zh="消费级全能片：饱和度高、对比强、暖，街拍一眼认得出。",
        ops=[("wb", (1.030, 1.000, 0.955)), ("curve", 0.11), ("sat", 1.15),
             ("split", (-2, 1, 3), (4, 1, -5), 1.6), ("rolloff", 0.02)],
        why="Ultramax 400 是 Kodak 的消费级主力，公开卖点是 versatile / vivid colour；"
            "消费片普遍比专业片更饱和更硬。→ 升饱和(1.15) + 加对比(+0.11) + 暖(1.03/0.955) + "
            "青阴影/暖高光。"),
    "250d-5207": dict(
        module="KODAK_5207", name="Kodak Vision3 250D 5207", manuf="Kodak", year=2009, iso=250,
        medium="cine (ECN-2)", dm="status M", kind="color", group="经典胶片",
        title="Kodak Vision3 250D + character layer - daylight cine",
        zh="日光中性、低对比、高光柔，阴影微青——电影负片的宽容度。",
        ops=[("wb", (0.995, 1.000, 1.005)), ("curve", -0.08), ("sat", 0.95),
             ("split", (-3, 2, 4), (5, 2, -6), 1.6), ("rolloff", 0.03)],
        why="Kodak 对 Vision3 250D 的公开描述是 daylight balance / wide latitude / "
            "highlight retention；电影负片本身反差低。→ 中性白平衡、最低对比(-0.08)、"
            "略降饱和(0.95)、青阴影+暖高光、更强的软膝(0.03)。"),
    "500t-5219": dict(
        module="KODAK_5219", name="Kodak Vision3 500T 5219", manuf="Kodak", year=2009, iso=500,
        medium="cine (ECN-2)", dm="status M", kind="color", group="经典胶片",
        title="Kodak Vision3 500T + character layer - tungsten cine",
        zh="钨丝灯暖调、阴影偏青、高光偏品红——夜戏/室内一眼可辨。",
        ops=[("wb", (1.060, 1.000, 0.935)), ("curve", 0.15), ("sat", 0.92),
             ("split", (-7, 2, 9), (7, -2, 5), 1.6), ("rolloff", 0.02)],
        why="Kodak 的 Vision3 500T 是 3200 K 钨丝灯平衡的电影负片；公开描述是 tungsten balance，"
            "常见观感是整体暖、阴影压青、高光带品红。→ 暖(1.06/0.935) + 加对比(+0.15) + "
            "降饱和(0.92，电影负片不艳) + 青阴影(-7,2,9)/1000 + 品红高光(7,-2,5)/1000。"),
    "gold-200": dict(
        module="KODAK_GOLD_200", name="Kodak Gold 200", manuf="Kodak", year=2007, iso=200,
        medium="photo (C-41)", dm="status M", kind="color", group="经典胶片",
        title="Kodak Gold 200 + character layer - golden warm",
        zh="金黄暖调、中间调厚、高光黄——Gold 的招牌。",
        ops=[("wb", (1.050, 1.000, 0.925)), ("curve", 0.02), ("sat", 1.06),
             ("split", (-2, 1, 5), (6, 2, -8), 1.6), ("rolloff", 0.02)],
        why="Gold 200 的名字就是它的卖点：golden / warm colour。→ 金黄白平衡(1.05/0.925)、"
            "中间调略加对比(+0.02)、升饱和(1.06)、青阴影+强黄高光(6,2,-8)/1000。"),
    "ektar-100": dict(
        module="KODAK_EKTAR_100", name="Kodak Ektar 100", manuf="Kodak", year=2008, iso=100,
        medium="photo (C-41)", dm="status M", kind="color", group="经典胶片",
        title="Kodak Ektar 100 + character layer - vivid cool",
        zh="极高饱和、偏冷、高对比、细颗粒，风景向一眼可辨。",
        ops=[("wb", (0.985, 1.000, 1.010)), ("curve", 0.15), ("sat", 1.15),
             ("split", (0, 0, 4), (1, 1, -3), 1.6), ("rolloff", 0.02)],
        why="Kodak 把 Ektar 100 定位成 the world's finest grain colour negative，"
            "公开描述强调 vivid colour / high saturation；实拍共识是偏冷、反差大。→ "
            "微冷白平衡(0.985/1.010) + 最高饱和(1.15) + 最高对比(+0.15) + 冷阴影(0,0,4)/1000。"),
    "trix-400": dict(
        module="KODAK_TRI_X_400", name="Kodak Tri-X 400", manuf="Kodak", year=2007, iso=400,
        medium="photo (B&W)", dm="bw", kind="mono", group="黑白",
        title="Kodak Tri-X 400 - black and white (no character layer)",
        zh="经典黑白负片：中高对比、高光滚降；纯灰，不受角色层影响。",
        ops=[("grey", (0.2126, 0.7152, 0.0722)), ("rolloff", 0.02)],
        why="Tri-X 已经是纯黑白（引擎 B&W 链路 + 通道混合去色），**不加任何角色参数**；"
            "卡表 Cb/Cr 恒等于 32。"),
}

DOC = """look: {id}   （v2 = 引擎基底 + 角色层）
分组: {group}
一句话: {zh}

管线（输入 RGB ∈ [0,1] = sRGB 编码的相机 JPEG；逐像素顺序应用，最后整体裁到 [0,1]）:
 0) 光谱胶片引擎（基底，物理可信的部分）
    negative = {film}（{manuf} {year}，{iso} ISO，{medium}，density {dm}），数据来自 Kodak 公开数据手册
    print    = 无（mode=full + inversion=True：负片经数字反相直接"扫描"，不经过印片）
    input_colorspace = sRGB，output_gamut = Rec. 709，output_gamma = sRGB
    exp_kelvin = {kel} K，projector_kelvin = 6500 K，exp_comp = 0 档，tint = 0
    dye_inhibition = 0.5，color_masking = 0.5，push_pull = 0，white_clip = 开，inversion_gamma = 3.0
    采样：33³ 均匀 RGB 晶格；无后置滤波
 1) **角色层（v2 新增；每维 ≤ ±15%，在引擎之后、归一化之前）**
{charmath}
 2) 归一化：x ← clip((x − {lv0:.4f})/({lv1:.4f} − {lv0:.4f}))^1（表最大值 → 0.975，中性黑点 → 0.012）
 3) 平滑：对 33³ 表做 3×3×3 可分离核 (1/4, 1/2, 1/4)、边界复制（只作用在 LUT 表上，抑制 9³
    卡表承载不了的高频；对图像影响 ≤ 1/255，拟合 +1.5 dB）
{monoline}
角色依据（公开说法）: {why}

生成: recipes/vision3/build_character.py（v2）。基底 = spectral_film_lut，MIT © 2026 Jan Lohse，
      commit ab50bea7e67bece2156e3f3659af159991b05530；胶片数据 = Kodak 数据手册的数字化。
      角色层是本仓库加的，不是引擎输出、也不是厂商数据。
源: {cube}  ({rows} 组 33^3 采样)
卡表: NOVALUT.BIN  2948 B  serial=0x{serial:08X}  gamut={gamut}
{fitline}
psnr9（17³ RGB 面上，卡表 vs 源 .cube）: all {psnr_all:.2f} dB / 实拍子集 {psnr_real:.2f} dB /
        灰轴 {psnr_gray:.2f} dB   （闸门 ≥ 24 dB）
黑白点（neutral 轴，0 → 1）: {black} → {white}
角色层强度: 与 v1（同片名、纯引擎版）的节点平均距离 {dv1}/255（这一层改了多少）
sha256: {sha}

怎么用: 把 NOVALUT.BIN 拷到 SD 卡根目录（文件名必须正好是 NOVALUT.BIN），
        NOVAHOLD.CFG 里 LUTHOOK=1 LUTSTR=4；菜单 Looks 页 "LUT strength" 可 0/25/50/75/100% 调强度。
"""


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def smooth_table(v: np.ndarray, w=(0.25, 0.5, 0.25)) -> np.ndarray:
    out = v
    for ax in range(3):
        pad = [(1, 1) if i == ax else (0, 0) for i in range(3)] + [(0, 0)]
        p = np.pad(out, pad, mode="edge")
        n = v.shape[ax]
        idx = np.arange(n)
        out = (w[0] * np.take(p, idx, axis=ax) + w[1] * np.take(p, idx + 1, axis=ax)
               + w[2] * np.take(p, idx + 2, axis=ax))
    return out


def write_cube(path: Path, vals: np.ndarray, title: str, header: str) -> int:
    n = vals.shape[0]
    lines = ["# " + ln for ln in header.splitlines()]
    lines += ['TITLE "%s"' % title, "LUT_3D_SIZE %d" % n,
              "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    lines += ["%.6f %.6f %.6f" % tuple(v) for v in vals.reshape(-1, 3)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return n ** 3


def compose_preview(chart, src, card, look_id, st_look, st_fid):
    from PIL import Image, ImageDraw, ImageFont

    def img01(a):
        return Image.fromarray((np.clip(a, 0, 1) * 255.0 + 0.5).astype(np.uint8))

    def font(size, bold=False):
        for name in (("msyhbd.ttc" if bold else "msyh.ttc"), "simsun.ttc", "segoeui.ttf"):
            p = Path("C:/Windows/Fonts") / name
            try:
                if p.exists():
                    return ImageFont.truetype(str(p), size)
            except Exception:                                   # noqa: BLE001
                pass
        return ImageFont.load_default()

    W, H = 700, 450
    pad, top, labelh = 8, 54, 16
    canvas = Image.new("RGB", (2 * W + 3 * pad, top + 2 * (labelh + H + pad) + pad), (18, 18, 20))
    d = ImageDraw.Draw(canvas)
    d.text((pad, 8), "look: %s (v2: engine + character)" % look_id,
           fill=(255, 255, 255), font=font(16, True))
    d.text((pad, 28), "strength vs original: dE76 %.1f / mean %.1f/255    "
                      "card 9^3 vs cube 33^3: dE76 %.2f / mean %.2f/255 / p99 %.2f"
           % (st_look["mean_de76"], st_look["mean"], st_fid["mean_de76"],
              st_fid["mean"], st_fid["p99"]), fill=(235, 235, 235), font=font(12))
    panels = [("1. original", chart), ("2. source .cube 33^3", src),
              ("3. card NOVALUT.BIN 9^3", card), ("4. card vs cube, x4", None)]
    for i, (title, arr) in enumerate(panels):
        col, row = i % 2, i // 2
        x = pad + col * (W + pad)
        y = top + row * (labelh + H + pad)
        d.text((x, y), title, fill=(235, 235, 235), font=font(12))
        y += labelh
        if arr is None:
            diff = np.abs(card - src).max(axis=-1)
            gray = np.clip(diff * 4.0, 0, 1)
            panel = img01(np.stack([gray, gray, gray], -1))
        else:
            panel = img01(arr).resize((W, H), Image.LANCZOS)
        canvas.paste(panel, (x, y))
    return canvas


def node_codes(path: Path, C2N) -> np.ndarray:
    """729 nodes -> 8-bit Y/Cb/Cr codes (same unit as verify_library's difference gate)."""
    t = np.zeros((9, 9, 9, 3))
    for (iy, icb, icr, y, cb, cr) in C2N.unpack(Path(path).read_bytes()[C2N.HDR:]):
        t[iy, icb, icr] = (y, cb, cr)
    flat = t.reshape(-1, 3)
    return np.where(flat <= 56.0, 4.0 * flat, 224.0 + (flat - 56.0) * 31.0 / 7.0)


def contact_sheet(ids, out_root, out_path):
    from PIL import Image, ImageDraw, ImageFont

    def font(size):
        for name in ("msyh.ttc", "segoeui.ttf"):
            p = Path("C:/Windows/Fonts") / name
            try:
                if p.exists():
                    return ImageFont.truetype(str(p), size)
            except Exception:                                   # noqa: BLE001
                pass
        return ImageFont.load_default()

    W, H, PAD, LAB = 460, 330, 10, 22
    cols, rows = 2, 4
    sheet = Image.new("RGB", (cols * (W + PAD) + PAD, rows * (H + LAB + PAD) + PAD), (18, 18, 20))
    d = ImageDraw.Draw(sheet)
    f = font(14)
    for i, lid in enumerate(ids):
        p = out_root / lid / "preview.png"
        if not p.exists():
            continue
        im = Image.open(p).convert("RGB")
        left = im.crop((0, 54, im.width // 2, im.height))
        left.thumbnail((W, H), Image.LANCZOS)
        x = PAD + (i % cols) * (W + PAD)
        y = PAD + (i // cols) * (H + LAB + PAD)
        d.text((x, y), "%s  —  %s" % (lid, "B&W" if lid == "trix-400" else "color"),
               fill=(230, 230, 230), font=f)
        sheet.paste(left, (x, y + LAB))
    sheet.save(out_path)
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--raw-dir", default=str(ROOT / ".tmp_vision3" / "raw"))
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    out_root = Path(a.out)
    out_root.mkdir(parents=True, exist_ok=True)
    only = {s.strip() for s in a.only.split(",") if s.strip()}

    mk = _load("mklooks", ROOT / "out" / "luts" / "build" / "mklooks.py")
    RL = _load("renderlib", ROOT / "out" / "luts" / "build" / "renderlib.py")
    C2N = _load("cube2novalut", ROOT / "tools" / "cube2novalut.py")

    raw = {}
    for lid, spec in CHARACTER.items():
        if only and lid not in only:
            continue
        cache = Path(a.raw_dir) / (lid + ".npy")
        if cache.exists():
            raw[lid] = np.load(cache)
            continue
        import spectral_film_lut as sfl
        from spectral_film_lut.film_spectral import FilmSpectral
        from spectral_film_lut.core import utils
        neg = FilmSpectral(getattr(sfl, spec["module"]))
        tab = utils.create_lut(negative_film=neg, print_film=None, lut_size=SIZE, cube=False,
                               **ENGINE)
        raw[lid] = tab.transpose(2, 1, 0, 3).copy()
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.save(cache, raw[lid])
        print("[engine] %s computed + cached -> %s" % (lid, cache))

    chart = RL.make_chart((1400, 900))
    summary = []
    codes = {}
    for lid, spec in CHARACTER.items():
        if only and lid not in only:
            continue
        d = out_root / lid
        d.mkdir(parents=True, exist_ok=True)
        vals = np.clip(mk.apply_ops(raw[lid], spec["ops"]), 0.0, 1.0)
        b = float(vals[0, 0, 0].mean())
        w = float(vals.max())
        g = (w - b) / (0.975 - 0.012)
        lv0, lv1 = b - 0.012 * g, b - 0.012 * g + g
        vals = np.clip(smooth_table(np.clip(mk.apply_ops(vals, [("levels", lv0, lv1, 1.0)]),
                                            0.0, 1.0)), 0.0, 1.0)
        charmath = ["1.%s" % ln for ln in mk.describe_ops(spec["ops"])]

        cube = d / (lid + ".cube")
        rows = write_cube(cube, vals, spec["title"],
                          "generated by recipes/vision3/build_character.py (v2: spectral_film_lut "
                          "MIT base + character layer) for %s" % spec["name"])

        binp = d / "NOVALUT.BIN"
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "cube2novalut.py"), str(cube),
                            "-o", str(binp), "--gamut", "auto", "--title", spec["title"],
                            "--meta", "--fit"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0 or not binp.exists():
            print(r.stdout[-800:], r.stderr[-800:])
            raise SystemExit("conversion failed for %s" % lid)
        meta = json.loads(Path(str(binp) + ".meta.json").read_text(encoding="utf-8"))

        flat = [tuple(v) for v in vals.reshape(-1, 3)]
        sample_codes = np.frombuffer(C2N.build_table(SIZE, [0., 0., 0.], [1., 1., 1.], flat,
                                                     gamut=meta["gamut"]),
                                     np.uint8).reshape(C2N.NODES, 3)
        card_codes = np.zeros((C2N.NODES, 3), np.uint8)
        for (iy, icb, icr, y, cb, cr) in C2N.unpack(binp.read_bytes()[C2N.HDR:]):
            card_codes[(iy * 9 + icb) * 9 + icr] = (y, cb, cr)
        m_sample = C2N.psnr9(SIZE, [0., 0., 0.], [1., 1., 1.], flat, sample_codes)
        m_card = C2N.psnr9(SIZE, [0., 0., 0.], [1., 1., 1.], flat, card_codes)

        src = RL.apply_cube01(chart, RL.load_cube(str(cube)))
        card = RL.apply_bin01(chart, RL.load_bin_table(str(binp)))
        st_look = RL.stats(chart, src)
        st_fid = RL.stats(src, card)
        compose_preview(chart, src, card, lid, st_look, st_fid).save(d / "preview.png")

        dev = np.maximum(np.abs(card_codes[:, 1].astype(np.int16) - 32),
                         np.abs(card_codes[:, 2].astype(np.int16) - 32))
        dc_nodes_max = int(dev.max())
        dc_image = float(np.mean(np.sqrt(np.sum(RL.srgb_to_lab(card)[..., 1:] ** 2, axis=-1))))
        if spec["kind"] == "mono":
            if dc_nodes_max != 0:
                raise SystemExit("%s: B&W look must keep card Cb/Cr == 32, max dev %d"
                                 % (lid, dc_nodes_max))
            monoline = ("黑白校验: 卡表 729 个节点 Cb/Cr 全部 = 32（ΔC_nodes mean/max = 0/0）；"
                        "渲染后平均 Lab C* = %.3f\n" % dc_image)
        else:
            monoline = ""

        codes[lid] = node_codes(binp, C2N)
        v1 = HERE / lid / "NOVALUT.BIN"
        dv1 = (float(np.mean(np.linalg.norm(codes[lid] - node_codes(v1, C2N), axis=1)))
               if v1.exists() else float("nan"))

        fitline = ("拟合: 9³ 最小二乘（相机 YCbCr 晶格；%d 采样点，%d 轮再拟合，取候选 %d/%d；"
                   "较点采样 %+.2f dB）"
                   % (meta.get("fit_samples", 0), meta.get("fit_iter", 0),
                      meta.get("fit_chosen", 0) + 1, meta.get("fit_candidates", 0),
                      m_card["psnr_all"] - m_sample["psnr_all"]))
        doc = DOC.format(
            id=lid, group=spec["group"], zh=spec["zh"], film=spec["name"], manuf=spec["manuf"],
            year=spec["year"], iso=spec["iso"], medium=spec["medium"], dm=spec["dm"],
            kel=6500, charmath="\n".join("    " + ln for ln in charmath),
            why=spec["why"], lv0=lv0, lv1=lv1, monoline=monoline,
            cube=cube.name, rows=rows, serial=int(meta.get("serial", 0)),
            gamut=meta.get("gamut", "auto"), fitline=fitline,
            psnr_all=m_card["psnr_all"], psnr_real=m_card["psnr_real"],
            psnr_gray=m_card["psnr_gray"],
            black=np.round(vals[0, 0, 0], 3), white=np.round(vals[-1, -1, -1], 3),
            dv1="%.2f" % dv1 if np.isfinite(dv1) else "n/a",
            sha=meta.get("sha256", ""))
        (d / "说明.txt").write_text(doc, encoding="utf-8")

        summary.append(dict(id=lid, kind=spec["kind"], rows=rows,
                            psnr_fit=round(m_card["psnr_all"], 2),
                            psnr_sample=round(m_sample["psnr_all"], 2),
                            psnr_real=round(m_card["psnr_real"], 2),
                            psnr_gray=round(m_card["psnr_gray"], 2),
                            passes=bool(m_card["passes"]), serial=meta.get("serial"),
                            sha256=meta.get("sha256"), gamut=meta.get("gamut"),
                            black=[round(float(x), 4) for x in vals[0, 0, 0]],
                            white=[round(float(x), 4) for x in vals[-1, -1, -1]],
                            strength_mean255=round(st_look["mean"], 2),
                            delta_c_nodes_max=dc_nodes_max,
                            delta_c_image_lab_c=round(dc_image, 3),
                            dist_vs_v1=round(dv1, 2) if np.isfinite(dv1) else None,
                            character_ops=[op[0] for op in spec["ops"]],
                            character_doc=charmath, why=spec["why"]))
        print("%-13s psnr9=%.2f  serial=0x%08X  strength=%5.1f  vs_v1=%5.2f"
              % (lid, m_card["psnr_all"], int(meta.get("serial", 0)), st_look["mean"], dv1))

    # ---- pairwise + metrics
    ids = list(codes)
    pairs = []
    for i, x in enumerate(ids):
        for y in ids[i + 1:]:
            pairs.append((float(np.mean(np.linalg.norm(codes[x] - codes[y], axis=1))), x, y))
    pairs.sort()
    (HERE / "pairwise-v2.tsv").write_text(
        "\n".join("%s\t%s\t%.2f" % (x, y, d) for d, x, y in pairs) + "\n", encoding="utf-8")
    minimum = pairs[0] if pairs else (float("nan"), "", "")
    for m in summary:
        near = min((d for d, x, y in pairs if m["id"] in (x, y)), default=float("nan"))
        m["nearest_v2"] = {"dist255": round(near, 2)} if np.isfinite(near) else None
    (HERE / "metrics-v2.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not only:
        contact_sheet([m["id"] for m in summary], out_root, HERE / "contact-sheet-v2.png")
    print("\npairwise: %d pairs, min %.2f/255 (%s vs %s), gate 8.00 -> %s"
          % (len(pairs), minimum[0], minimum[1], minimum[2],
             "PASS" if minimum[0] >= 8.0 else "FAIL"))
    return 0 if minimum[0] >= 8.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
