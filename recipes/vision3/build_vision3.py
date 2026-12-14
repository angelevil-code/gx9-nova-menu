#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_vision3.py -- Kodak Vision3 250D (5207) / 500T (5219) look -> 33^3 .cube -> 2948 B NOVALUT.BIN

    python recipes/vision3/build_vision3.py [--raw-dir DIR] [--only ID[,ID]]

The look is NOT hand-drawn: it is computed by a spectral film model from the Kodak datasheet data
that spectral_film_lut (MIT, (c) 2026 Jan Lohse) publishes.  Pipeline per stock:

    sRGB JPEG  --decode-->  scene linear  --spectral upsampling-->  per-layer exposure
      --> Vision3 negative characteristic curve + spectral density (5207 / 5219)
      --> digital inversion "scan" (mode=full, print=None, inversion=True, inversion_gamma=3.0)
      --> Rec.709 + sRGB encode  ==>  33^3 table

then our own documented look ops (white balance / split tone / soft knee) and a closing linear
level normalisation, exactly in the style of out/luts/*/说明.txt.

Everything it writes lives under recipes/vision3/ .  Requires:
    python -m pip install numpy spectral_film_lut pillow
(the spectral model needs numpy/scipy/colour-science/numba/matplotlib; pip pulls them in)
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

# ---------------------------------------------------------------- spectral engine settings
ENGINE = dict(mode="full", input_colorspace="sRGB", output_gamut="Rec. 709",
              gamma_func="sRGB", exp_kelvin=6500, projector_kelvin=6500,
              dye_inhibition=0.5, color_masking=0.5, inversion=True, inversion_gamma=3.0,
              push_pull=0.0, white_clip=True)

FILMS = {
    "250d-5207": dict(
        module="KODAK_5207", name="Kodak Vision3 250D 5207", manuf="Kodak", year=2009, iso=250,
        medium="cine (ECN-2)", dm="status M", kel=6500, kind="color", group="经典胶片",
        title="Kodak Vision3 250D 5207 - daylight cine negative",
        zh="日光平衡电影负片扫描感：中低对比、阴影微青、高光柔，肤色自然偏暖。",
        pre=[("split", (-3, 2, 4), (5, 2, -6), 1.6), ("rolloff", 0.02)],
        note="5207 的 Kodak 数据手册特性曲线 / 光谱灵敏度 / 染料密度，经光谱模型算到 33³；"
             "走数字反相扫描（不是印片），所以黑位轻抬、高光滚降柔和。分离调色只是把"
             "\"轻微青绿阴影 + 高光微暖\"这两个已知特征写实，不改动引擎给的色相骨架。"),
    "500t-5219": dict(
        module="KODAK_5219", name="Kodak Vision3 500T 5219", manuf="Kodak", year=2009, iso=500,
        medium="cine (ECN-2)", dm="status M", kel=6500, kind="color", group="经典胶片",
        title="Kodak Vision3 500T 5219 - tungsten cine negative",
        zh="钨丝灯平衡电影负片：整体偏暖、对比略高于 250D、阴影略青。",
        pre=[("wb", (1.06, 1.0, 0.94)), ("curve", 0.08),
             ("split", (5, 1, -6), (3, 0, -4), 1.6), ("rolloff", 0.02)],
        note="5219 的 Kodak 数据手册曲线给出比 5207 略高的反差；钨丝灯片的暖调由白平衡/染料层"
             "增益 (+6% R / -6% B) 与暖分离调色补上（引擎本身在 6500 K 场景下把两支片都归一到中性，"
             "所以偏暖是 look 选择，不是引擎算出来的）。"),
    # ---- 用户点名的四支（前 4 支）：只做"引擎 + 归一化"，不加任何自创调色 ----
    "portra-400": dict(
        module="KODAK_PORTRA_400", name="Kodak Portra 400", manuf="Kodak", year=2010, iso=400,
        medium="photo (C-41)", dm="status M", kel=6500, kind="color", group="经典胶片",
        title="Kodak Portra 400 - portrait negative",
        zh="柔和暖调人像负片：低对比、肤色偏暖、阴影微绿、高光滚降柔和。",
        pre=[("rolloff", 0.02)],
        note="Portra 400 数据手册的特性曲线 + 光谱灵敏度 + 染料密度直接算出来，没有加分离调色/白平衡；"
             "暖肤色与低反差来自胶片本身的染料与曲线。"),
    "portra-800": dict(
        module="KODAK_PORTRA_800", name="Kodak Portra 800", manuf="Kodak", year=1998, iso=800,
        medium="photo (C-41)", dm="status M", kel=6500, kind="color", group="经典胶片",
        title="Kodak Portra 800 - high speed portrait negative",
        zh="高感光度人像负片：对比与饱和度高于 400、阴影偏品红、颗粒感对应的观感更「厚」。",
        pre=[("rolloff", 0.02)],
        note="Portra 800 数据手册曲线天生比 400 更陡、更饱和；本 look 未做额外调色。"),
    "ultramax-400": dict(
        module="KODAK_ULTRAMAX_400", name="Kodak Ultramax 400", manuf="Kodak", year=2007, iso=400,
        medium="photo (C-41)", dm="status M", kel=6500, kind="color", group="经典胶片",
        title="Kodak Ultramax 400 - consumer negative",
        zh="消费级全能负片：饱和度高、红黄浓、阴影偏冷，日常街拍感强。",
        pre=[("rolloff", 0.02)],
        note="Ultramax 400 的染料与曲线本身就比专业片更浓；本 look 未做额外调色。"),
    "trix-400": dict(
        module="KODAK_TRI_X_400", name="Kodak Tri-X 400", manuf="Kodak", year=2007, iso=400,
        medium="photo (B&W)", dm="bw", kel=6500, kind="mono", group="黑白",
        title="Kodak Tri-X 400 - black and white negative",
        zh="经典黑白负片：中高对比、颗粒感、阴影压得住、高光有滚降。",
        pre=[("grey", (0.2126, 0.7152, 0.0722)), ("rolloff", 0.02)],
        note="Tri-X 走的是引擎的 B&W 链路（density_measure=bw，单通道密度→反相），"
             "输出本来就无彩色；第 1 步的通道混合去色把引擎白点带来的极小色偏强制归零，"
             "保证卡表 Cb/Cr 恒等于 32。"),
    # ---- 两支备用 ----
    "gold-200": dict(
        module="KODAK_GOLD_200", name="Kodak Gold 200", manuf="Kodak", year=2007, iso=200,
        medium="photo (C-41)", dm="status M", kel=6500, kind="color", group="经典胶片",
        title="Kodak Gold 200 - consumer warm negative",
        zh="金色消费片：高光暖黄、阴影青、整体偏金黄，日常感强。",
        pre=[("rolloff", 0.02)],
        note="Gold 200 数据手册的染料偏黄直接来自引擎；与 out/luts/gold-200（我们自己写的公式）"
             "是两条独立路线，可以对照。"),
    "ektar-100": dict(
        module="KODAK_EKTAR_100", name="Kodak Ektar 100", manuf="Kodak", year=2008, iso=100,
        medium="photo (C-41)", dm="status M", kel=6500, kind="color", group="经典胶片",
        title="Kodak Ektar 100 - vivid fine grain negative",
        zh="高饱和细颗粒负片：红最浓、阴影偏冷、反差脆，风景向。",
        pre=[("rolloff", 0.02)],
        note="Ektar 100 的染料与曲线给出高饱和；本 look 未做额外调色。"),
}

DOC = """look: {id}
分组: {group}
一句话: {zh}

管线（输入 RGB ∈ [0,1] = sRGB 编码的相机 JPEG；逐像素顺序应用，最后整体裁到 [0,1]）:
 0) 光谱胶片引擎（这条 look 的主体，不是经验曲线）
    negative = {film}（{manuf} {year}，{iso} ISO，{medium}，density {dm}），数据来自 Kodak 公开数据手册
    print    = 无（mode=full + inversion=True：负片经数字反相直接"扫描"，不经过印片）
    input_colorspace = sRGB，output_gamut = Rec. 709，output_gamma = sRGB
    exp_kelvin = {kel} K，projector_kelvin = 6500 K，exp_comp = 0 档，tint = 0
    dye_inhibition = 0.5，color_masking = 0.5，push_pull = 0，white_clip = 开，inversion_gamma = 3.0
    采样：33³ 均匀 RGB 晶格；无后置滤波
{math}
{monoline}来源依据: {note}

生成: recipes/vision3/build_vision3.py（光谱引擎 spectral_film_lut，MIT © 2026 Jan Lohse，
      commit ab50bea7e67bece2156e3f3659af159991b05530；胶片数据 = Kodak 数据手册的数字化）
源: {cube}  ({rows} 组 33^3 采样)
卡表: NOVALUT.BIN  2948 B  serial=0x{serial:08X}  gamut={gamut}
{fitline}
psnr9（17³ RGB 面上，卡表 vs 源 .cube）: all {psnr_all:.2f} dB / 实拍子集 {psnr_real:.2f} dB /
        灰轴 {psnr_gray:.2f} dB   （闸门 ≥ 24 dB）
黑白点（neutral 轴，0 → 1）: {black} → {white}
sha256: {sha}

怎么用: 把 NOVALUT.BIN 拷到 SD 卡根目录（文件名必须正好是 NOVALUT.BIN），
        NOVAHOLD.CFG 里 LUTHOOK=1 LUTSTR=4；菜单 Looks 页 "LUT strength" 可 0/25/50/75/100% 调强度。
"""


# ---------------------------------------------------------------- helpers (read-only imports)
def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tool(name: str, rel: str):
    p = ROOT / rel
    if not p.exists():
        raise SystemExit("missing %s (run from the nova-gx9 workspace)" % p)
    return _load(name, p)


def grid(size=SIZE):
    """cube node order: red varies fastest -> array axes [b][g][r], last axis (R,G,B)."""
    g = np.linspace(0.0, 1.0, size)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")
    return np.stack([r, gg, b], axis=-1)


def write_cube(path: Path, vals: np.ndarray, title: str, header: str) -> int:
    n = vals.shape[0]
    lines = ["# " + ln for ln in header.splitlines()]
    lines += ['TITLE "%s"' % title, "LUT_3D_SIZE %d" % n,
              "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    lines += ["%.6f %.6f %.6f" % tuple(v) for v in vals.reshape(-1, 3)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return n ** 3


def smooth_table(v: np.ndarray, w=(0.25, 0.5, 0.25)) -> np.ndarray:
    """3x3x3 separable smoothing of the 33^3 table (edge replicate), one axis at a time."""
    out = v
    for ax in range(3):
        pad = [(1, 1) if i == ax else (0, 0) for i in range(3)] + [(0, 0)]
        p = np.pad(out, pad, mode="edge")
        n = v.shape[ax]
        idx = np.arange(n)
        out = (w[0] * np.take(p, idx, axis=ax)
               + w[1] * np.take(p, idx + 1, axis=ax)
               + w[2] * np.take(p, idx + 2, axis=ax))
    return out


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
    d.text((pad, 8), "look: %s" % look_id, fill=(255, 255, 255), font=font(16, True))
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


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="comma separated look ids")
    ap.add_argument("--raw-dir", default="", help="cache dir with <id>.npy raw spectral tables")
    ap.add_argument("--out", default=str(HERE))
    a = ap.parse_args()
    out_root = Path(a.out)
    only = {s.strip() for s in a.only.split(",") if s.strip()}

    mk = _tool("mklooks", "out/luts/build/mklooks.py")          # the library's op maths + doc strings
    RL = _tool("renderlib", "out/luts/build/renderlib.py")      # chart, cube/bin rendering, metrics
    C2N = _tool("cube2novalut", "tools/cube2novalut.py")        # the card packer

    # spectral engine (import only when we actually have to recompute)
    raw = {}
    for lid, spec in FILMS.items():
        if only and lid not in only:
            continue
        cached = Path(a.raw_dir) / (lid + ".npy") if a.raw_dir else None
        if cached and cached.exists():
            raw[lid] = np.load(cached)
            print("[cache] %s %s" % (lid, raw[lid].shape))
            continue
        import spectral_film_lut as sfl
        from spectral_film_lut import film_spectral
        from spectral_film_lut.core import utils
        data = getattr(sfl, spec["module"])
        neg = film_spectral.FilmSpectral(data)
        tab = utils.create_lut(negative_film=neg, print_film=None, lut_size=SIZE, cube=False,
                               **ENGINE)
        raw[lid] = tab.transpose(2, 1, 0, 3).copy()             # [r][g][b] -> [b][g][r]
        if a.raw_dir:
            np.save(cached, raw[lid])                            # keep the 33^3 spectral table
        print("[engine] %s black=%s white=%s" %
              (lid, np.round(raw[lid][0, 0, 0], 3), np.round(raw[lid][-1, -1, -1], 3)))

    chart = RL.make_chart((1400, 900))
    summary = []
    for lid, spec in FILMS.items():
        if only and lid not in only:
            continue
        d = out_root / lid
        d.mkdir(parents=True, exist_ok=True)
        vals = mk.apply_ops(raw[lid], spec["pre"])
        # closing linear normalisation: table max -> 0.975 (nothing is clipped)
        b = float(vals[0, 0, 0].mean())
        w = float(vals.max())
        g = (w - b) / (0.975 - 0.012)
        ops = list(spec["pre"]) + [("levels", b - 0.012 * g, b - 0.012 * g + g, 1.0)]
        vals = np.clip(mk.apply_ops(raw[lid], ops), 0.0, 1.0)
        vals = np.clip(smooth_table(vals), 0.0, 1.0)
        math = mk.describe_ops(ops) + [
            "%d) 平滑：对 33³ 表做 3×3×3 可分离核 (1/4, 1/2, 1/4)、边界复制（只作用在 LUT 表上，"
            "抑制 9³ 卡表承载不了的高频；对图像的影响 ≤ 1/255，拟合 +1.5 dB）" % (len(ops) + 1)]

        cube = d / (lid + ".cube")
        header = ("generated by recipes/vision3/build_vision3.py from spectral_film_lut (MIT, "
                  "Jan Lohse) datasheet model of %s" % spec["name"])
        rows = write_cube(cube, vals, spec["title"], header)

        binp = d / "NOVALUT.BIN"
        cmd = [sys.executable, str(ROOT / "tools" / "cube2novalut.py"), str(cube),
               "-o", str(binp), "--gamut", "auto", "--title", spec["title"], "--meta", "--fit"]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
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

        # 2x2 preview: original | source cube | card BIN | difference
        src = RL.apply_cube01(chart, RL.load_cube(str(cube)))
        card = RL.apply_bin01(chart, RL.load_bin_table(str(binp)))
        st_look = RL.stats(chart, src)
        st_fid = RL.stats(src, card)
        compose_preview(chart, src, card, lid, st_look, st_fid).save(d / "preview.png")

        # chroma audit: the card's 729 nodes must not carry colour for a B&W stock
        dev = np.maximum(np.abs(card_codes[:, 1].astype(np.int16) - 32),
                         np.abs(card_codes[:, 2].astype(np.int16) - 32))
        dc_nodes_mean, dc_nodes_max = float(dev.mean()), int(dev.max())
        lab = RL.srgb_to_lab(card)
        dc_image = float(np.sqrt(lab[..., 1] ** 2 + lab[..., 2] ** 2).mean())
        if spec["kind"] == "mono":
            if dc_nodes_max != 0:
                raise SystemExit("%s: B&W look must keep card Cb/Cr == 32, max dev %d"
                                 % (lid, dc_nodes_max))
            monoline = ("黑白校验: 卡表 729 个节点的 Cb/Cr 全部 = 32（ΔC_nodes mean/max = 0/0，"
                        "6-bit 码单位）；渲染后测试图平均 Lab C* = %.3f（0 = 纯灰）\n"
                        % dc_image)
        else:
            monoline = ""

        fitline = ("拟合: 9³ 最小二乘（相机 YCbCr 晶格；%d 采样点，%d 轮再拟合，取候选 %d/%d；"
                   "较点采样 %+.2f dB）"
                   % (meta.get("fit_samples", 0), meta.get("fit_iter", 0),
                      meta.get("fit_chosen", 0) + 1, meta.get("fit_candidates", 0),
                      m_card["psnr_all"] - m_sample["psnr_all"]))
        doc = DOC.format(
            id=lid, group=spec["group"], zh=spec["zh"], film=spec["name"],
            manuf=spec["manuf"], year=spec["year"], iso=spec["iso"], medium=spec["medium"],
            dm=spec["dm"], kel=spec["kel"],
            math="\n".join(" " + ln for ln in math),
            note=spec["note"], monoline=monoline, cube=cube.name, rows=rows,
            serial=int(meta.get("serial", 0)), gamut=meta.get("gamut", "auto"),
            fitline=fitline, psnr_all=m_card["psnr_all"], psnr_real=m_card["psnr_real"],
            psnr_gray=m_card["psnr_gray"],
            black=np.round(vals[0, 0, 0], 3), white=np.round(vals[-1, -1, -1], 3),
            sha=meta.get("sha256", ""))
        (d / "说明.txt").write_text(doc, encoding="utf-8")
        summary.append(dict(id=lid, rows=rows, psnr_fit=round(m_card["psnr_all"], 2),
                            psnr_sample=round(m_sample["psnr_all"], 2),
                            psnr_real=round(m_card["psnr_real"], 2),
                            psnr_gray=round(m_card["psnr_gray"], 2),
                            passes=bool(m_card["passes"]), serial=meta.get("serial"),
                            sha256=meta.get("sha256"), gamut=meta.get("gamut"),
                            black=[round(float(x), 4) for x in vals[0, 0, 0]],
                            white=[round(float(x), 4) for x in vals[-1, -1, -1]],
                            mean_de76_vs_original=round(st_look["mean_de76"], 2),
                            card_vs_cube_de76=round(st_fid["mean_de76"], 3),
                            card_vs_cube_mean255=round(st_fid["mean"], 3),
                            card_vs_cube_p99=round(st_fid["p99"], 3),
                            kind=spec["kind"],
                            delta_c_nodes_mean=round(dc_nodes_mean, 4),
                            delta_c_nodes_max=dc_nodes_max,
                            delta_c_image_lab_c=round(dc_image, 3),
                            ops_doc=math))
        print("%-14s %d rows  psnr9 fit=%.2f dB (%s)  serial=0x%08X  %s"
              % (lid, rows, m_card["psnr_all"], "PASS" if m_card["passes"] else "FAIL",
                 int(meta.get("serial", 0)), d))
    (out_root / "metrics.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
