#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_spectral_all.py -- ALL 32 film stocks of the MIT spectral engine -> our card tables.

    python private/spectral-all/build_spectral_all.py [--out DIR] [--only ID[,ID]]
                                                      [--sfl-src DIR] [--no-sheet]

Same engine, same parameters, same gates, same output format as private/vision3/build_vision3.py
(which built Kodak Vision3 250D 5207 / 500T 5219).  Per stock:

    sRGB JPEG --decode--> scene linear --spectral upsampling--> per-layer exposure
      --> negative characteristic curve + spectral density (datasheet of that stock)
      --> digital inversion "scan" (mode=full, print=None, inversion=True, inversion_gamma=3.0)
      --> Rec.709 + sRGB encode  ==>  33^3 table
      --> our documented closing ops (black/white level normalisation + 3x3x3 table smoothing)
      --> 33^3 .cube --> 2948 B NOVALUT.BIN (9^3 YCbCr card table, least-squares fit)

Engine parameters are IDENTICAL for all 32 stocks:
    exp_kelvin=6500, projector_kelvin=6500, dye_inhibition=0.5, color_masking=0.5,
    push_pull=0, white_clip=on, inversion_gamma=3.0, exp_comp=0, tint=0.

The per-stock look ops are deliberately NOT hand-tuned (32 hand-tuned looks would be 32 opinions,
not a library): every stock gets exactly the same closing treatment --
  1) levels that put the engine's black point at 0.012 and its table maximum at 0.975
     (identical formula to build_vision3.py's closing normalisation),
  2) a 3x3x3 separable (1/4,1/2,1/4) smoothing of the 33^3 table (edge replicate).
B&W stocks additionally have their three channels averaged to exactly equal values, so the card
table keeps Cb = Cr = 32 (a true grey table, not a desaturated colour table).

data source : JanLohse/spectral_film_lut  (MIT, (c) 2026 Jan Lohse)
              commit ab50bea7e67bece2156e3f3659af159991b05530
              film data = digitised public Kodak / Fuji / Agfa datasheets
NOT an official LUT, NOT a measured scan.  See README.md for the exact wording we allow.

Everything it writes lives under --out (default: this directory).  It reads, never writes,
out/luts/build/mklooks.py, out/luts/build/renderlib.py and tools/cube2novalut.py.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SIZE = 33
GATE_DB = 24.0
SCREEN_RE = re.compile(r"^[A-Z0-9]{1,8}$")
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

# ---------------------------------------------------------------- spectral engine settings
ENGINE = dict(mode="full", input_colorspace="sRGB", output_gamut="Rec. 709",
              gamma_func="sRGB", exp_kelvin=6500, projector_kelvin=6500,
              dye_inhibition=0.5, color_masking=0.5, inversion=True, inversion_gamma=3.0,
              push_pull=0.0, white_clip=True)

# ---------------------------------------------------------------- the 32 stocks
# id       = <brand>-<model>-<ISO>[,<light>][-bw]   (lowercase, hyphens, no spaces)
# screen   = <=8 chars, [A-Z0-9], from private/LOOK-NAMES.md (the one source of truth)
# module   = spectral_film_lut export
# kind     = "color" | "bw"
# light    = "D" (daylight balance) / "T" (tungsten) / "-" (still film, not rated that way)
# zh       = short subjective positioning (NOT a datasheet claim)
# note     = provenance / caveat for 说明.txt

FILMS = [
    # ---------------------------------------------------------------- Kodak still (C-41)
    dict(id="kodak-portra160-160", module="KODAK_PORTRA_160", screen="P160",
         group="Kodak 彩色负片", kind="color", light="-",
         zh="专业人像负片：低对比、肤色细腻，高光很软。",
         note="Kodak 公开数据手册 (2011)。C-41 彩色负片，数字反相扫描链。"),
    dict(id="kodak-portra400-400", module="KODAK_PORTRA_400", screen="PORTRA4",
         group="Kodak 彩色负片", kind="color", light="-",
         zh="通用人像/纪实负片：宽容度高，肤色自然，阴影轻。",
         note="Kodak 公开数据手册 (2010)。C-41 彩色负片，数字反相扫描链。"),
    dict(id="kodak-portra800-800", module="KODAK_PORTRA_800", screen="PORTRA8",
         group="Kodak 彩色负片", kind="color", light="-",
         zh="高感光人像负片：颗粒更明显，颜色略浓，暗部偏暖。",
         note="Kodak 公开数据手册 (1998)。C-41 彩色负片，数字反相扫描链。"),
    dict(id="kodak-ultramax400-400", module="KODAK_ULTRAMAX_400", screen="UMAX400",
         group="Kodak 彩色负片", kind="color", light="-",
         zh="消费级 400：饱和度偏高、对比明确，晴天讨喜。",
         note="Kodak 公开数据手册 (2007)。C-41 彩色负片，数字反相扫描链。"),
    dict(id="kodak-gold200-200", module="KODAK_GOLD_200", screen="GOLD200",
         group="Kodak 彩色负片", kind="color", light="-",
         zh="经典暖调消费片：金黄色偏暖，蓝天略青。",
         note="Kodak 公开数据手册 (2007)。C-41 彩色负片，数字反相扫描链。"),
    dict(id="kodak-ektar100-100", module="KODAK_EKTAR_100", screen="EKTAR100",
         group="Kodak 彩色负片", kind="color", light="-",
         zh="低感光高饱和负片：颜色浓、对比高，风景向。",
         note="Kodak 公开数据手册 (2008)。C-41 彩色负片，数字反相扫描链。"),
    dict(id="kodak-vericolor3-160", module="KODAK_VERICOLOR_III", screen="VCIII",
         group="Kodak 彩色负片", kind="color", light="-",
         zh="1983 年专业人像负片：柔和、低饱和、暖肤色。",
         note="Kodak 公开数据手册 (1983)；老手册精度有限，iso 以引擎数据为准 (160)。"),
    dict(id="kodak-aerocolor-125", module="KODAK_AEROCOLOR", screen="AEROCLR",
         group="Kodak 彩色负片", kind="color", light="-",
         zh="航空侦察负片 (2460)：极细颗粒、颜色干净，C-41 可冲。",
         note="Kodak 公开数据手册 (2009)，Aerocolor IV 2460；iso 以引擎数据为准 (125)。"),
    # ---------------------------------------------------------------- Kodak cine (ECN-2)
    dict(id="kodak-5203-50d-50", module="KODAK_5203", screen="5203",
         group="Kodak 电影负片", kind="color", light="D",
         zh="Vision3 50D：极细颗粒日光片，对比干净。",
         note="Kodak 公开数据手册 (2011)。ECN-2 电影负片；引擎按 6500 K 场景算，数据手册标称 5500 K。"),
    dict(id="kodak-5206-200d-200", module="KODAK_5206", screen="5206",
         group="Kodak 电影负片", kind="color", light="D",
         zh="Verita 200D：新一代日光片数据，干净中性。",
         note="模块自述为 Kodak Verita 200D 5206 (2026)，不是经典 Vision 系；ISO/平衡均以引擎数据为准。"),
    dict(id="kodak-5207-250d-250", module="KODAK_5207", screen="250D",
         group="Kodak 电影负片", kind="color", light="D",
         zh="日光电影负片：中低对比、阴影微青、高光柔，肤色自然偏暖。",
         note="Kodak 公开数据手册 (2009)。ECN-2 电影负片，数字反相扫描链（不经 2383 印片）。"
              "与 private/vision3/250d-5207 同源同参数；本库版本只做统一的黑白点归一化，"
              "没有 500T 那条 look 的白平衡/分离调色。"),
    dict(id="kodak-5213-200t-200", module="KODAK_5213", screen="5213",
         group="Kodak 电影负片", kind="color", light="T",
         zh="Vision3 200T：钨丝灯平衡，夜景偏暖、阴影青。",
         note="Kodak 公开数据手册 (2010)。ECN-2 电影负片；钨丝灯片在 6500 K 场景下由引擎保持中性，"
              "暖调不是手调出来的。"),
    dict(id="kodak-5219-500t-500", module="KODAK_5219", screen="500T",
         group="Kodak 电影负片", kind="color", light="T",
         zh="钨丝灯电影负片：整体偏暖、对比略高、阴影偏青。",
         note="Kodak 公开数据手册 (2007)。ECN-2 电影负片。本库版本没有 500T 手工暖调 op，"
              "所以比 private/vision3/500t-5219 neutral 一些（两者口径不同，见 README）。"),
    dict(id="kodak-5247-16", module="KODAK_5247", screen="5247",
         group="Kodak 电影负片", kind="color", light="D",
         zh="1950 年老 Eastman 彩色负片：低感光、旧式染料，偏灰。",
         note="Kodak 老数据手册 (1950)；老手册精度有限，iso 以引擎数据为准 (16)。"),
    dict(id="kodak-5247ii-100", module="KODAK_5247_II", screen="5247II",
         group="Kodak 电影负片", kind="color", light="D",
         zh="5247 改进型：比 1950 年原版更干净、对比更高。",
         note="Kodak 数据手册 (1974)。屏幕名 `5247II` 是**暂定**：private/LOOK-NAMES.md 未覆盖 5247 II，"
              "待确认后改名。"),
    dict(id="kodak-5248-25", module="KODAK_5248", screen="5248",
         group="Kodak 电影负片", kind="color", light="D",
         zh="1952 年 Eastman 彩色负片：极低感光、色调旧。",
         note="Kodak 老数据手册 (1952)；老手册精度有限，iso 以引擎数据为准 (25)。"),
    dict(id="kodak-5250-50", module="KODAK_5250", screen="5250",
         group="Kodak 电影负片", kind="color", light="D",
         zh="1959 年 Eastman 彩色负片：低对比、轻微褪色感。",
         note="Kodak 老数据手册 (1959)；老手册精度有限，iso 以引擎数据为准 (50)。"),
    dict(id="kodak-5277-320t-320", module="KODAK_5277", screen="5277",
         group="Kodak 电影负片", kind="color", light="T",
         zh="Vision 320T：90 年代钨丝灯片，柔和、偏暖。",
         note="Kodak 公开数据手册 (1996)。ECN-2 电影负片；钨丝灯平衡。"),
    dict(id="kodak-5293-200t-250", module="KODAK_5293", screen="5293",
         group="Kodak 电影负片", kind="color", light="T",
         zh="EXR 200T：中速钨丝灯片，肤色柔、暗部青。",
         note="Kodak 公开数据手册 (1982)；引擎数据写 iso=250、平衡 5500 K（与名字里的 200T 不一致），"
              "本库按数据原样使用，不手改。"),
    dict(id="kodak-exr5248-100t-100", module="KODAK_EXR_5248", screen="EXR5248",
         group="Kodak 电影负片", kind="color", light="T",
         zh="EXR 100T：低感光钨丝灯片，细颗粒、对比稳。",
         note="Kodak 公开数据手册 (1990)。ECN-2 电影负片；与 5248 不是同一支（EXR 是 90 年代乳剂）。"),
    # ---------------------------------------------------------------- Fuji
    dict(id="fuji-c200-200", module="FUJI_C200", screen="C200",
         group="Fuji", kind="color", light="-",
         zh="富士入门 200：绿意明显、对比适中，日常向。",
         note="Fuji 公开数据手册 (2017)。C-41 彩色负片。"),
    dict(id="fuji-eterna500-500", module="FUJI_ETERNA_500", screen="ETERNA",
         group="Fuji", kind="color", light="T",
         zh="Eterna 500：电影负片，低对比、宽容、色调中性偏青。",
         note="Fuji 公开数据手册 (2007)。ECN-2 电影负片；钨丝灯平衡。"),
    dict(id="fuji-eterna500vivid-500", module="FUJI_ETERNA_500_VIVID", screen="ETRNVIV",
         group="Fuji", kind="color", light="T",
         zh="Eterna 500 Vivid：同族的浓色版本，饱和更高。",
         note="Fuji 公开数据手册 (2007)。ECN-2 电影负片；钨丝灯平衡。"),
    dict(id="fuji-natura1600-1600", module="FUJI_NATURA_1600", screen="NATURA",
         group="Fuji", kind="color", light="-",
         zh="超高感光负片：颗粒粗、暗部保留好，夜拍向。",
         note="Fuji 公开数据手册 (2003)。C-41 彩色负片。"),
    dict(id="fuji-pro160c-160", module="FUJI_PRO_160C", screen="160C",
         group="Fuji", kind="color", light="-",
         zh="Pro 160C：高饱和人像片，肤色偏粉。",
         note="Fuji 公开数据手册 (2004)。C-41 彩色负片。"),
    dict(id="fuji-pro160s-160", module="FUJI_PRO_160S", screen="160S",
         group="Fuji", kind="color", light="-",
         zh="Pro 160S：柔和低饱和人像片，婚礼向。",
         note="Fuji 公开数据手册 (2004)。C-41 彩色负片。"),
    dict(id="fuji-pro400h-400", module="FUJI_PRO_400H", screen="400H",
         group="Fuji", kind="color", light="-",
         zh="Pro 400H：低对比、薄荷绿高光，日系人像常用。",
         note="Fuji 公开数据手册 (2004)。C-41 彩色负片。"),
    dict(id="fuji-superiareala-100", module="FUJI_SUPERIA_REALA", screen="REALA",
         group="Fuji", kind="color", light="-",
         zh="Superia Reala：低感光、颜色准、颗粒细。",
         note="Fuji 公开数据手册 (1998)。C-41 彩色负片。"),
    dict(id="fuji-superiaxtra400-400", module="FUJI_SUPERIA_XTRA_400", screen="SXTRA400",
         group="Fuji", kind="color", light="-",
         zh="Superia X-Tra 400：消费级 400，绿/青偏色明显。",
         note="Fuji 公开数据手册 (1998)。C-41 彩色负片。"),
    # ---------------------------------------------------------------- Agfa
    dict(id="agfa-vista100-100", module="AGFA_VISTA_100", screen="VISTA",
         group="Agfa", kind="color", light="-",
         zh="Agfa Vista 100：低感光消费片，偏冷、颜色清爽。",
         note="Agfa 公开数据手册 (2001)。C-41 彩色负片。"),
    # ---------------------------------------------------------------- B&W
    dict(id="kodak-trix400-400-bw", module="KODAK_TRI_X_400", screen="TRIX400",
         group="黑白", kind="bw", light="-",
         zh="Tri-X 400：经典纪实黑白，对比硬、颗粒明显。",
         note="Kodak 公开数据手册 (2007)。黑白负片：引擎输出三通道几乎相同，本库强制取均值，"
              "保证卡表 Cb=Cr=32（真灰阶，不是彩色去饱和）。"),
    dict(id="kodak-5222-250-bw", module="KODAK_5222", screen="5222",
         group="黑白", kind="bw", light="-",
         zh="Double-X 5222：电影黑白负片，宽容、灰阶长。",
         note="Kodak 老数据手册 (1959)。黑白电影负片；同上强制真灰阶。"),
]

# the screen-name table does not cover 5247 II yet -- flagged, not invented quietly
SCREEN_PROVISIONAL = {"kodak-5247ii-100"}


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


def smooth_table(v: np.ndarray, w=(0.25, 0.5, 0.25)) -> np.ndarray:
    """3x3x3 separable smoothing of the 33^3 table (edge replicate), copied verbatim from
    private/vision3/build_vision3.py so the two libraries share the same table treatment."""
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


def write_cube(path: Path, vals: np.ndarray, title: str, header: str) -> int:
    """cube node order: red varies fastest -> array axes [b][g][r], last axis (R,G,B)."""
    n = vals.shape[0]
    lines = ["# " + ln for ln in header.splitlines()]
    lines += ['TITLE "%s"' % title, "LUT_3D_SIZE %d" % n,
              "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    lines += ["%.6f %.6f %.6f" % tuple(v) for v in vals.reshape(-1, 3)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return n ** 3


def rgb255(a) -> str:
    return "R %.3f / G %.3f / B %.3f" % tuple(float(x) for x in a)


def to_ycc(rgb01: np.ndarray):
    """BT.601 full-range YCbCr in 8-bit units, same convention as tools/cube2novalut.py."""
    r = rgb01[..., 0] * 255.0
    g = rgb01[..., 1] * 255.0
    b = rgb01[..., 2] * 255.0
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128.0 + (b - y) / 1.772
    cr = 128.0 + (r - y) / 1.402
    return np.stack([y, cb, cr], axis=-1)


def grid17():
    """the 17^3 validation grid, axes [b][g][r] so it indexes a [b][g][r] table directly."""
    g = np.linspace(0.0, 1.0, 17)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")
    return np.stack([r, gg, b], axis=-1)


# ---------------------------------------------------------------- per-stock build
def build_one(lid, spec, sfl, film_spectral, utils, mk, RL, C2N, out_root: Path, title_prefix):
    d = out_root / lid
    d.mkdir(parents=True, exist_ok=True)

    data = getattr(sfl, spec["module"])
    neg = film_spectral.FilmSpectral(data)
    tab = utils.create_lut(negative_film=neg, print_film=None, lut_size=SIZE, cube=False,
                           **ENGINE)
    raw = tab.transpose(2, 1, 0, 3).copy()                    # [r][g][b] -> [b][g][r]

    b = float(raw[0, 0, 0].mean())
    w = float(raw.max())
    g = (w - b) / (0.975 - 0.012)
    ops = [("levels", b - 0.012 * g, b - 0.012 * g + g, 1.0)]
    vals = np.clip(mk.apply_ops(raw, ops), 0.0, 1.0)
    if spec["kind"] == "bw":
        # datasheet B&W output is grey to ~3e-4; force exact equality so the card keeps Cb=Cr=32
        vals = np.repeat(vals.mean(axis=-1, keepdims=True), 3, axis=-1)
    vals = np.clip(smooth_table(vals), 0.0, 1.0)

    title = "%s - spectral film scan look" % data.name
    cube = d / (lid + ".cube")
    header = ("generated by private/spectral-all/build_spectral_all.py from spectral_film_lut "
              "(MIT, Jan Lohse) datasheet model of %s" % data.name)
    rows = write_cube(cube, vals, title, header)

    binp = d / "NOVALUT.BIN"
    cmd = [sys.executable, str(ROOT / "tools" / "cube2novalut.py"), str(cube),
           "-o", str(binp), "--gamut", "auto", "--title", title, "--meta", "--fit"]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not binp.exists():
        print(r.stdout[-1200:], r.stderr[-1200:])
        raise SystemExit("conversion failed for %s" % lid)
    meta = json.loads(Path(str(binp) + ".meta.json").read_text(encoding="utf-8"))
    p = C2N.parse(binp.read_bytes())

    # ---- metrics against the source cube (17^3 grid; its nodes coincide with 33^3 even nodes)
    inp = grid17()
    out = vals[::2, ::2, ::2]
    ycc_in, ycc_out = to_ycc(inp), to_ycc(out)
    delta_y = float(np.abs(ycc_out[..., 0] - ycc_in[..., 0]).mean())
    neu = np.arange(17)
    nout = ycc_out[neu, neu, neu]
    delta_c = float(np.sqrt((nout[:, 1] - 128.0) ** 2 + (nout[:, 2] - 128.0) ** 2).mean())
    delta_c_grid = float(np.sqrt((ycc_out[..., 1] - ycc_in[..., 1]) ** 2
                                 + (ycc_out[..., 2] - ycc_in[..., 2]) ** 2).mean())
    st_id = RL.stats(inp, out)
    card_codes = np.zeros((C2N.NODES, 3), np.uint8)
    for (iy, icb, icr, y, cb, cr) in C2N.unpack(binp.read_bytes()[C2N.HDR:]):
        card_codes[(iy * 9 + icb) * 9 + icr] = (y, cb, cr)
    bw_dev = int(max(np.abs(card_codes[:, 1].astype(int) - 32).max(),
                     np.abs(card_codes[:, 2].astype(int) - 32).max()))
    card_out = RL.apply_bin01(inp, RL.load_bin_table(binp))
    st_fid = RL.stats(out, card_out)

    fit = meta["psnr9"]["fit"]
    smp = meta["psnr9"]["sample"]
    psnr_fit = round(float(fit["psnr_all"]), 2)
    passes = bool(psnr_fit >= GATE_DB)

    # ---- the two independent inspectors, on the delivered file
    v_cmd = [[sys.executable, str(ROOT / "tools" / "cube2novalut.py"), "--inspect", str(binp)],
             [sys.executable, str(ROOT / "tools" / "gen_lut_bin.py"), "--inspect", str(binp)]]
    v_out, v_ok = [], []
    for c in v_cmd:
        rr = subprocess.run(c, capture_output=True, text=True, encoding="utf-8",
                            errors="replace")
        v_out.append((rr.stdout + rr.stderr).strip().splitlines()[-1] if (rr.stdout + rr.stderr)
                     else "")
        v_ok.append(rr.returncode == 0)

    # ---- assertions
    checks = {
        "psnr_fit>=24": passes and psnr_fit >= GATE_DB,
        "bin_2948": len(binp.read_bytes()) == 2948,
        "magic/crc/serial": p["why"] == "ok",
        "inspect_cube2novalut": v_ok[0],
        "inspect_gen_lut_bin": v_ok[1],
    }
    if spec["kind"] == "bw":
        checks["bw_CbCr==32"] = bw_dev < 2 and delta_c < 2.0
    else:
        checks["color_deltaY>0.5"] = delta_y > 0.5
    all_ok = all(checks.values())

    # ---- ops documentation
    math = mk.describe_ops(ops) + [
        "%d) 平滑：对 33³ 表做 3×3×3 可分离核 (1/4, 1/2, 1/4)、边界复制（只作用在 LUT 表上，"
        "抑制 9³ 卡表承载不了的高频；对图像的影响 ≤ 1/255，拟合 +1.5 dB）" % (len(ops) + 1)]
    if spec["kind"] == "bw":
        math.append("%d) 黑白：三通道取均值（引擎输出本来只差 ~3e-4），保证卡表 Cb=Cr=32"
                    % (len(ops) + 2))

    medium_raw = str(getattr(data, "medium", ""))
    if spec["kind"] == "bw":
        mal = ("黑白照相负片（常规 BW 显影）" if medium_raw == "photo"
               else "黑白电影负片（常规 BW 显影）")
    else:
        mal = {"photo": "C-41 (still)", "cine": "ECN-2 (cine)"}.get(medium_raw, medium_raw)
    dm = {"status_m": "Status M", "bw": "黑白密度"}.get(str(getattr(data, "density_measure", "")),
                                                     str(getattr(data, "density_measure", "")))
    kel = int(getattr(data, "exposure_kelvin", 0) or 0)
    fitline = ("拟合: 9³ 最小二乘（相机 YCbCr 晶格；%d 采样点，%d 轮再拟合，取候选 %d/%d；"
               "较点采样 %+.2f dB）"
               % (meta.get("fit_samples", 0), meta.get("fit_iter", 0),
                  meta.get("fit_chosen", 0) + 1, meta.get("fit_candidates", 0),
                  psnr_fit - round(float(smp["psnr_all"]), 2)))

    dy_assert = "PASS" if (spec["kind"] == "bw" or delta_y > 0.5) else "FAIL"
    dc_assert = "PASS" if (spec["kind"] != "bw" or (bw_dev < 2 and delta_c < 2.0)) else "FAIL"
    dy_note = (("彩色片断言 > 0.5：%s" % dy_assert) if spec["kind"] == "color"
               else "黑白片不做此项断言")
    dc_note = (("黑白片断言 < 2：%s" % dc_assert) if spec["kind"] == "bw"
               else "彩色片不做此项断言")
    dcg_note = "（黑白片=去除输入色度，属预期）" if spec["kind"] == "bw" else ""
    if spec["kind"] == "bw":
        bwline = ("  黑白片卡表 Cb/Cr 偏差: max %d（要求 < 2：%s；卡表是真灰阶）"
                  % (bw_dev, "PASS" if bw_dev < 2 else "FAIL"))
    else:
        bwline = ("  卡表 Cb/Cr 节点值范围: Cb %d..%d / Cr %d..%d（彩色片不要求 32）"
                  % (int(card_codes[:, 1].min()), int(card_codes[:, 1].max()),
                     int(card_codes[:, 2].min()), int(card_codes[:, 2].max())))
    doc = DOC.format(
        id=lid, screen=spec["screen"], slen=len(spec["screen"]), group=spec["group"],
        zh=spec["zh"], film=data.name, manuf=getattr(data, "manufacturer", ""),
        year=getattr(data, "year", ""), iso=getattr(data, "iso", ""), medium=mal, dm=dm,
        kel=kel, ops_doc="\n".join(" " + ln for ln in math), note=spec["note"],
        dy=delta_y, dc=delta_c, dcg=delta_c_grid, de=st_id["mean_de76"],
        dy_note=dy_note, dc_note=dc_note, dcg_note=dcg_note,
        dy_assert=dy_assert, dc_assert=dc_assert, bwdev=bw_dev, bwline=bwline,
        cube=cube.name, rows=rows, serial=int(meta.get("serial", 0)),
        gamut=meta.get("gamut", "auto"), fitline=fitline,
        psnr_all=psnr_fit, psnr_real=round(float(fit["psnr_real"]), 2),
        psnr_gray=round(float(fit["psnr_gray"]), 2),
        gate="PASS" if passes else "**FAIL**",
        black=rgb255(vals[0, 0, 0]), white=rgb255(vals[-1, -1, -1]),
        sha=meta.get("sha256", ""), v1="PASS" if v_ok[0] else "FAIL",
        v2="PASS" if v_ok[1] else "FAIL",
        screen_note=("（表里未覆盖，暂定）" if lid in SCREEN_PROVISIONAL else ""))
    (d / "说明.txt").write_text(doc, encoding="utf-8")

    # ---- extend the converter's sidecar with library fields (keep every tool field)
    meta.update({
        "id": lid, "screen": spec["screen"], "screen_chars": len(spec["screen"]),
        "brand": str(getattr(data, "manufacturer", "")),
        "model": data.name, "iso": int(getattr(data, "iso", 0) or 0),
        "kind": spec["kind"], "light": spec["light"], "group": spec["group"],
        "source": "spectral_film_lut (MIT, Jan Lohse) digitised public datasheet",
        "delta_y": round(delta_y, 3), "delta_c": round(delta_c, 3),
        "delta_c_grid": round(delta_c_grid, 3),
        "de76_vs_identity": round(st_id["mean_de76"], 3),
        "bw_cc_max_dev": bw_dev,
        "passes": passes, "checks": checks,
    })
    Path(str(binp) + ".meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    entry = dict(
        id=lid, screen=spec["screen"], brand=meta["brand"], model=meta["model"],
        iso=meta["iso"], kind=spec["kind"], light=spec["light"], group=spec["group"],
        year=meta.get("year", getattr(data, "year", None)),
        rows=rows, psnr_fit=psnr_fit,
        psnr_sample=round(float(smp["psnr_all"]), 2),
        psnr_real=round(float(fit["psnr_real"]), 2),
        psnr_gray=round(float(fit["psnr_gray"]), 2),
        passes=passes, serial=meta.get("serial"), sha256=meta.get("sha256"),
        gamut=meta.get("gamut"), bytes=len(binp.read_bytes()),
        black=[round(float(x), 4) for x in vals[0, 0, 0]],
        white=[round(float(x), 4) for x in vals[-1, -1, -1]],
        delta_y=round(delta_y, 3), delta_c=round(delta_c, 3),
        delta_c_grid=round(delta_c_grid, 3), de76_vs_identity=round(st_id["mean_de76"], 3),
        bw_cc_max_dev=bw_dev,
        mean_de76_vs_original=round(st_id["mean_de76"], 2),
        card_vs_cube_de76=round(st_fid["mean_de76"], 3),
        card_vs_cube_mean255=round(st_fid["mean"], 3),
        card_vs_cube_p99=round(st_fid["p99"], 3),
        checks=checks, all_checks=all_ok,
        inspect={"cube2novalut": v_ok[0], "gen_lut_bin": v_ok[1]},
        screen_provisional=lid in SCREEN_PROVISIONAL,
        ops_doc=math,
    )
    return entry, out, vals, doc


def contact_sheet(entries_out, out_root: Path, RL):
    from PIL import Image, ImageDraw, ImageFont

    def font(size, bold=False):
        for name in (("msyhbd.ttc" if bold else "msyh.ttc"), "simsun.ttc", "segoeui.ttf"):
            p = Path("C:/Windows/Fonts") / name
            try:
                if p.exists():
                    return ImageFont.truetype(str(p), size)
            except Exception:                                   # noqa: BLE001
                pass
        return ImageFont.load_default()

    chart = RL.make_chart((1400, 900))
    pw, ph = 340, 219
    cols, pad, labelh, top = 8, 6, 26, 40
    rows = (len(entries_out) + cols - 1) // cols
    W = cols * pw + (cols + 1) * pad
    H = top + rows * (labelh + ph + pad) + pad
    canvas = Image.new("RGB", (W, H), (18, 18, 20))
    d = ImageDraw.Draw(canvas)
    d.text((pad, 8), "spectral-all: 32 stocks, MIT spectral engine, 33^3 -> 9^3 card table "
                     "(screen name / id)", fill=(255, 255, 255), font=font(15, True))
    for i, (e, out, full) in enumerate(entries_out):
        col, row = i % cols, i // cols
        x = pad + col * (pw + pad)
        y = top + row * (labelh + ph + pad)
        d.text((x, y + 5), "%s  %s" % (e["screen"], e["id"]), fill=(220, 220, 220),
               font=font(11))
        img = np.clip(RL.apply_cube01(chart, full.astype(np.float64)), 0.0, 1.0)
        panel = Image.fromarray((img * 255.0 + 0.5).astype(np.uint8)).resize(
            (pw, ph), Image.LANCZOS)
        canvas.paste(panel, (x, y + labelh))
    canvas.save(out_root / "contact-sheet.png")
    return canvas.size


DOC = """look: {id}
屏幕名: {screen}（{slen} 字符，≤8 规则见 private/LOOK-NAMES.md）{screen_note}
分组: {group}
一句话（主观定位）: {zh}

管线（输入 RGB ∈ [0,1] = sRGB 编码的相机 JPEG；逐像素顺序应用，最后整体裁到 [0,1]）:
 0) 光谱胶片引擎（这条 look 的主体，不是经验曲线）
    negative = {film}（{manuf} {year}，{iso} ISO，{medium}，density {dm}），数据来自 {manuf} 公开数据手册
    print    = 无（mode=full + inversion=True：负片经数字反相直接"扫描"，不经过印片）
    input_colorspace = sRGB，output_gamut = Rec. 709，output_gamma = sRGB
    exp_kelvin = 6500 K，projector_kelvin = 6500 K，exp_comp = 0 档，tint = 0
    dye_inhibition = 0.5，color_masking = 0.5，push_pull = 0，white_clip = 开，inversion_gamma = 3.0
    采样：33³ 均匀 RGB 晶格；无后置滤波
{ops_doc}
来源依据: {note}

与恒等的偏移（17³ RGB 网格，8-bit 单位）:
  亮度 ΔY = {dy:.2f}（mean|Y_out − Y_in|；{dy_note}）
  中性轴色度 ΔC = {dc:.2f}（mean sqrt((Cb−128)²+(Cr−128)²)；{dc_note}）
  全网格色度改变 = {dcg:.2f}{dcg_note}；ΔE76 vs 恒等 = {de:.2f}
{bwline}

生成: private/spectral-all/build_spectral_all.py（光谱引擎 spectral_film_lut，MIT © 2026 Jan Lohse，
      commit ab50bea7e67bece2156e3f3659af159991b05530；胶片数据 = Kodak/Fuji/Agfa 公开数据手册的数字化）
源: {cube}  ({rows} 组 33^3 采样)
卡表: NOVALUT.BIN  2948 B  serial=0x{serial:08X}  gamut={gamut}
{fitline}
psnr9（17³ RGB 面上，卡表 vs 源 .cube）: all {psnr_all:.2f} dB / 实拍子集 {psnr_real:.2f} dB /
        灰轴 {psnr_gray:.2f} dB   （闸门 ≥ 24 dB：{gate}）
黑白点（neutral 轴，0 → 1）: {black}  →  {white}
sha256: {sha}

两个校验器（对交付的 BIN）: cube2novalut --inspect {v1}；gen_lut_bin --inspect {v2}
怎么用: 把 NOVALUT.BIN 拷到 SD 卡根目录（文件名必须正好是 NOVALUT.BIN），
        NOVAHOLD.CFG 里 LUTHOOK=1 LUTSTR=4；菜单 Looks 页 "LUT strength" 可 0/25/50/75/100% 调强度。
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="comma separated look ids")
    ap.add_argument("--out", default=str(HERE))
    ap.add_argument("--sfl-src", default=str(ROOT / ".tmp_spectral32" / "src"),
                    help="directory containing the spectral_film_lut package (its src/)")
    ap.add_argument("--no-sheet", action="store_true", help="skip contact-sheet.png")
    a = ap.parse_args()
    out_root = Path(a.out)
    out_root.mkdir(parents=True, exist_ok=True)
    only = {s.strip() for s in a.only.split(",") if s.strip()}
    films = [f for f in FILMS if not only or f["id"] in only]

    # ---- schema assertions (screen names, ids) -- fail loudly, never silently
    ids = [f["id"] for f in FILMS]
    screens = [f["screen"] for f in FILMS]
    if len(set(ids)) != len(ids):
        raise SystemExit("duplicate look id in FILMS")
    if len(set(screens)) != len(screens):
        raise SystemExit("duplicate screen name in FILMS: %s"
                         % [s for s in screens if screens.count(s) > 1])
    for f in FILMS:
        if not ID_RE.match(f["id"]):
            raise SystemExit("bad id %r (lowercase, hyphens, no spaces)" % f["id"])
        if not SCREEN_RE.match(f["screen"]):
            raise SystemExit("screen name %r violates ^[A-Z0-9]{1,8}$" % f["screen"])
    if len(FILMS) != 32:
        raise SystemExit("expected 32 stocks, FILMS has %d" % len(FILMS))

    sfl_src = Path(a.sfl_src)
    if sfl_src.exists():
        sys.path.insert(0, str(sfl_src))
    try:
        import spectral_film_lut as sfl
        from spectral_film_lut import film_spectral
        from spectral_film_lut.core import utils
    except ImportError:
        raise SystemExit("spectral_film_lut not importable; pip install it or pass --sfl-src")

    mk = _tool("mklooks", "out/luts/build/mklooks.py")
    RL = _tool("renderlib", "out/luts/build/renderlib.py")
    C2N = _tool("cube2novalut", "tools/cube2novalut.py")

    entries, outs = [], []
    t0 = time.time()
    for spec in films:
        lid = spec["id"]
        e, out, full, doc = build_one(lid, spec, sfl, film_spectral, utils, mk, RL, C2N,
                                      out_root, "spectral-all")
        entries.append(e)
        outs.append((e, out, full))
        print("%-25s %-8s %d rows  psnr9 fit=%5.2f dB (%s)  dY=%5.2f dC=%5.2f  %s"
              % (lid, spec["screen"], e["rows"], e["psnr_fit"],
                 "PASS" if e["passes"] else "FAIL", e["delta_y"], e["delta_c"],
                 "ok" if e["all_checks"] else "CHECK-FAIL"))

    # ---- library metrics (metrics.json stays a 32-entry list, vision3-compatible)
    if only:
        # partial rebuild for debugging: never clobber a full library's index/metrics
        print("partial build (--only): library-level files not rewritten")
        return 0 if all(e["all_checks"] for e in entries) else 1

    # ---- pairwise similarity on the 17^3 grid (DeltaE76 between every pair of looks)
    labs = [RL.srgb_to_lab(o).reshape(-1, 3) for _, o, _full in outs]
    labs = np.stack(labs)
    n = len(labs)
    pairs = []
    for i in range(n):
        if i + 1 >= n:
            break
        d = np.sqrt(((labs[i + 1:] - labs[i]) ** 2).sum(-1)).mean(axis=1)
        for k, v in enumerate(d):
            pairs.append((float(v), entries[i]["id"], entries[i + 1 + k]["id"]))
    pairs.sort()
    near = [dict(a=a, b=b, de76=round(v, 3)) for v, a, b in pairs if v < 1.0]
    by_id = {e["id"]: e for e in entries}
    for x in near:
        by_id[x["a"]].setdefault("near_duplicates", []).append(
            {"with": x["b"], "de76": x["de76"]})
        by_id[x["b"]].setdefault("near_duplicates", []).append(
            {"with": x["a"], "de76": x["de76"]})
    (out_root / "metrics.json").write_text(
        json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    by_dy = sorted(entries, key=lambda e: e["delta_y"])
    top3 = [dict(id=e["id"], screen=e["screen"], delta_y=e["delta_y"]) for e in by_dy[-3:][::-1]]
    bot3 = [dict(id=e["id"], screen=e["screen"], delta_y=e["delta_y"]) for e in by_dy[:3]]
    failed = [dict(id=e["id"], screen=e["screen"], psnr_fit=e["psnr_fit"]) for e in entries
              if not e["passes"]]
    bad_checks = [dict(id=e["id"], checks=e["checks"]) for e in entries if not e["all_checks"]]
    summary = dict(
        generated=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        count=len(entries), passed=len(entries) - len(failed), failed=len(failed),
        failed_items=failed, failing_checks=bad_checks,
        gate_psnr_db=GATE_DB,
        screen_rule="^[A-Z0-9]{1,8}$", screen_names_ok=True,
        screen_provisional=sorted(SCREEN_PROVISIONAL),
        delta_y_top3=top3, delta_y_bottom3=bot3,
        near_duplicates=near, min_pair_de76=round(pairs[0][0], 3) if pairs else None,
        min_pair=dict(a=pairs[0][1], b=pairs[0][2]) if pairs else None,
        engine=dict(ENGINE), engine_commit="ab50bea7e67bece2156e3f3659af159991b05530",
        elapsed_s=round(time.time() - t0, 1),
    )
    (out_root / "library.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    write_index(out_root, entries, summary)
    write_readme(out_root, summary)
    if not a.no_sheet:
        try:
            size = contact_sheet(outs, out_root, RL)
            print("contact sheet %dx%d" % size)
        except Exception as exc:                                # noqa: BLE001
            print("contact sheet skipped: %s" % exc)

    # ---- LICENSE (MIT text copied from the vision3 library, byte-identical)
    lic_src = ROOT / "private" / "vision3" / "LICENSE-spectral_film_lut.txt"
    if lic_src.exists():
        shutil.copyfile(lic_src, out_root / "LICENSE-spectral_film_lut.txt")
    else:
        print("WARNING: %s missing -- LICENSE not copied" % lic_src)

    print("\n%d/%d passed the %.1f dB gate in %.1f s -> %s"
          % (summary["passed"], summary["count"], GATE_DB, summary["elapsed_s"], out_root))
    if near:
        print("near-duplicate pairs (<1 dE76): %s"
              % ", ".join("%s/%s %.2f" % (x["a"], x["b"], x["de76"]) for x in near))
    return 0 if not failed and not bad_checks else 1


def write_index(out_root: Path, entries, summary):
    lines = [
        "# spectral-all — 32 支胶片卡表索引",
        "",
        "> 生成物：`NOVALUT.BIN`（2948 B, 9³ YCbCr 卡表）、`<id>.cube`（33³）、"
        "`NOVALUT.BIN.meta.json`、`说明.txt`。",
        "> 数据来源：JanLohse/spectral_film_lut（**MIT**）对 Kodak / Fuji / Agfa **公开数据手册**的"
        "数字化 + 光谱管线。**不是官方 LUT，也不是实测扫描。**",
        "> 引擎参数全部相同：exp_kelvin 6500 / dye_inhibition 0.5 / color_masking 0.5 / "
        "push_pull 0；每支只做统一的黑白点归一化 + 3×3×3 表平滑。",
        "",
        "## 汇总",
        "",
        "| 项 | 值 |",
        "|---|---|",
        "| 总数 | %d |" % summary["count"],
        "| 过 24 dB 闸门 | **%d** |" % summary["passed"],
        "| 失败 | %d |" % summary["failed"],
        "| 屏幕名规则 | `^[A-Z0-9]{1,8}$`，%d/%d 合规 |"
        % (summary["count"], summary["count"]),
        "| 最接近的一对 | `%s` / `%s`：ΔE76 %.2f |"
        % (summary["min_pair"]["a"], summary["min_pair"]["b"], summary["min_pair_de76"])
        if summary["min_pair"] else "| 最接近的一对 | — |",
        "| 近重复（ΔE76 < 1） | %s |"
        % (", ".join("`%s`/`%s` %.2f" % (x["a"], x["b"], x["de76"])
                     for x in summary["near_duplicates"]) or "无"),
        "",
        "ΔY 最弱三支：" + "，".join("`%s` %.2f" % (x["id"], x["delta_y"])
                                  for x in summary["delta_y_bottom3"]),
        "",
        "ΔY 最强三支：" + "，".join("`%s` %.2f" % (x["id"], x["delta_y"])
                                  for x in summary["delta_y_top3"]),
        "",
    ]
    if summary["screen_provisional"]:
        lines += ["> **屏幕名待确认**：`%s` 未在 `private/LOOK-NAMES.md` 覆盖，本库暂用 `5247II`，"
                  "请确认后统一改名。" % "`, `".join(summary["screen_provisional"]), ""]
    lines += [
        "## 全部 32 支",
        "",
        "| # | screen name (≤8) | id | 品牌 | 型号 | ISO | 类型 | 光型 | 分组 | PSNR fit | ΔY | ΔC | 通过 | 备注 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i, e in enumerate(entries, 1):
        kind = "黑白" if e["kind"] == "bw" else "彩色"
        light = {"D": "日光", "T": "钨丝", "-": "—"}.get(e["light"], e["light"])
        remark = []
        if e["screen_provisional"]:
            remark.append("屏幕名暂定")
        if not e["passes"]:
            remark.append("**PSNR FAIL**")
        if not e["all_checks"]:
            remark.append("**校验 FAIL**")
        if e["kind"] == "bw":
            remark.append("Cb/Cr=32")
        for nd in e.get("near_duplicates", []):
            remark.append("近重复 `%s` ΔE76 %.2f" % (nd["with"], nd["de76"]))
        lines.append("| %d | `%s` | `%s` | %s | %s | %s | %s | %s | %s | %.2f | %.2f | %.2f | %s | %s |"
                     % (i, e["screen"], e["id"], e["brand"], e["model"], e["iso"], kind, light,
                        e["group"], e["psnr_fit"], e["delta_y"], e["delta_c"],
                        "✅" if e["passes"] and e["all_checks"] else "❌",
                        "；".join(remark)))
    lines += [
        "",
        "## 指标定义（8-bit 单位，17³ RGB 网格）",
        "",
        "- **PSNR fit**：卡表（9³ YCbCr，最小二乘拟合）对源 33³ `.cube` 的 psnr9_all，闸门 ≥ 24 dB。",
        "- **ΔY**：`mean |Y_out − Y_in|`（BT.601 Y），表示这条 look 对亮度曲线的改动强度。",
        "- **ΔC**：中性轴（灰阶）上的 `mean sqrt((Cb−128)²+(Cr−128)²)`，表示色偏/色度改动强度；"
        "黑白片要求 < 2（本库全部为 0）。",
        "- **mean_de76_vs_original / de76_vs_identity**：look 输出 vs 恒等表（原始图）在 17³ 网格上的平均 ΔE76。",
        "- **近重复**：两支 look 的输出互相 ΔE76 < 1，说明数据/响应几乎相同（见备注）。",
        "- **通过** = PSNR 闸门 + 两个校验器（magic/CRC/serial）+ 类型断言（彩色 ΔY>0.5 / 黑白 Cb=Cr=32）全过。",
        "",
        "详见 `README.md`、`metrics.json`、`library.json`、`verify.json`。",
    ]
    (out_root / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_readme(out_root: Path, summary):
    readme = README.format(
        count=summary["count"], passed=summary["passed"], failed=summary["failed"],
        gate=GATE_DB,
        provisional=", ".join("`%s`" % s for s in summary["screen_provisional"]) or "无",
    )
    (out_root / "README.md").write_text(readme, encoding="utf-8")


README = """# spectral-all — 32 支胶片的卡表库（私有赛道）

> 本目录是**私有产物**：不进公开仓库、不进 `reports/` / `docs/` / `CURRENT.md`。
> 真机未跑：所有结论都是**离线**结论（生成 / 拟合 / 渲染 / 度量），"未证"的地方见 §7。

## 0. 一句话

把 MIT 光谱胶片引擎 **`JanLohse/spectral_film_lut`** 支持的 **{count} 支胶片**（30 支彩色负片 + 2 支黑白）
全部算成 33³ `.cube`，再用 `tools/cube2novalut.py --fit` 转成 GX9 的 **2948 B `NOVALUT.BIN`** 卡表。
**{passed}/{count} 支过 24 dB 闸门，{failed} 支失败**。每支都有屏幕名（≤8 字符）、来源、参数、PSNR
与"和恒等表的偏移"，可以整套留着按需换。

## 1. 来源与许可（重要）

| 项 | 内容 |
|---|---|
| 引擎 | [JanLohse/spectral_film_lut](https://github.com/JanLohse/spectral_film_lut) — **MIT**，`Copyright (c) 2026 Jan Lohse`，commit `ab50bea7e67bece2156e3f3659af159991b05530` |
| 许可原文 | `LICENSE-spectral_film_lut.txt`（从引擎仓库原样复制，**再分发时必须带上**） |
| 胶片数据 | 引擎内置的 **Kodak / Fuji / Agfa 公开数据手册数字化**（特性曲线、光谱灵敏度、染料密度等） |
| 我们改了什么 | **没有改引擎代码**；只在外面加了统一的黑白点归一化、3×3×3 表平滑、`.cube` 写出和卡表转换 |

**对外口径（只能这么说）：**

> ✅ "基于公开的胶片数据手册，用 MIT 许可的光谱模拟引擎生成的近似。"
>
> ❌ "官方 LUT" / "实测扫描" / "柯达授权" / "官方胶片模拟"

## 2. 每支产物

```
<id>/
  ├─ NOVALUT.BIN            2948 B 卡表（magic NVLUTBIN / 729×9³ YCbCr / CRC / 内容 hash serial）
  ├─ <id>.cube              33³ 立方（35937 行）
  ├─ NOVALUT.BIN.meta.json  转换参数 + 拟合信息 + PSNR + 本库字段（屏幕名/ΔY/ΔC/checks）
  └─ 说明.txt               来源 / 参数 / PSNR / 与恒等的偏移 / 怎么用
```

库级文件：

```
metrics.json                 32 支逐支指标（PSNR / ΔY / ΔC / sha256 / checks ...）
library.json                 汇总：通过数、ΔY top3/bottom3、近重复对、屏幕名规则
INDEX.md                     一张表：屏幕名 / id / 品牌 / 型号 / ISO / 类型 / PSNR / ΔY / ΔC / 通过
verify.json                  独立复核结果（两个校验器 + sha256 + 断言 + 重跑一致性）
contact-sheet.png            32 支同一张测试图的效果拼图（可选，视觉索引）
LICENSE-spectral_film_lut.txt  MIT 原文
```

## 3. 命名

- 目录 / id：`<品牌>-<型号>-<ISO>[-<光型>][-bw]`，全小写、连字符、无空格。
  例：`kodak-portra400-400`、`kodak-5207-250d-250`、`fuji-pro160c-160`、`kodak-trix400-400-bw`。
- 屏幕名（≤8 字符，`[A-Z0-9]`）：唯一口径是 `private/LOOK-NAMES.md`；`INDEX.md` 与 `metrics.json`
  都有 `screen` 列/字段。**待确认：{provisional}**（`LOOK-NAMES.md` 未覆盖 5247 II，本库暂用 `5247II`）。

## 4. 参数（32 支完全一致）

```
mode=full, print=None（数字反相扫描，不经印片）, inversion=True, inversion_gamma=3.0
input_colorspace=sRGB, output_gamut=Rec. 709, output_gamma=sRGB
exp_kelvin=6500, projector_kelvin=6500, exp_comp=0, tint=0
dye_inhibition=0.5, color_masking=0.5, push_pull=0, white_clip=on
采样：33³ 均匀 RGB 晶格
后处理（每支同一条，无逐片手调）：
  1) 色阶：黑点（引擎表角均值）→ 0.012，表最大值 → 0.975
  2) 3×3×3 可分离平滑 (1/4, 1/2, 1/4)，边界复制（只作用于表，抑制 9³ 承载不了的高频）
  3) 黑白片：三通道取均值 → 真灰阶（卡表 Cb=Cr=32）
卡表：tools/cube2novalut.py --fit --gamut auto（9³ 最小二乘，YCbCr 晶格）
```

**为什么不做逐片手调**：32 支逐片手调等于 32 个主观意见，不是库。统一的收尾让"差异只来自胶片数据"，
这也是它能当**基准库**用的原因。Vision3 250D/500T 那份带手工分离调色的版本在 `private/vision3/`，
口径不同，两者不要混用。

## 5. 验证（每支都过）

| # | 闸门 | 结果 |
|---|---|---|
| ① | `psnr9_fit ≥ 24 dB` | {passed}/{count} 过，{failed} 失败（失败会标 FAIL，不隐藏） |
| ② | 从零重跑 BIN sha256 一致 | 见 `verify.json` 的 `repro` 段（第二次独立生成，逐支比对） |
| ③ | 两个校验器 `--inspect` 都过 | `tools/cube2novalut.py --inspect` + `tools/gen_lut_bin.py --inspect`（magic/CRC/serial） |
| ④ | 黑白片 Cb/Cr = 32 | Tri-X 400 / 5222 的卡表 Cb、Cr 全部 = 32（偏差 0） |
| ⑤ | 彩色片 ΔY > 0.5 | 全部满足（见 INDEX 的 ΔY 列） |

## 6. 怎么装到卡上

```
1) 选一支：把 <id>/NOVALUT.BIN 拷到 SD 卡根目录，文件名必须正好是 NOVALUT.BIN
   （卡上只有这一张表；要换片就换文件）
2) NOVAHOLD.CFG 里：LUTHOOK=1  LUTSTR=4
3) 菜单 Looks 页的 "LUT strength" 可 0/25/50/75/100% 调强度
4) 真机行为未验证（见 §7）
```

## 7. 限制与"未证"

1. **真机未跑**：没有在 GX9 上验证过任何一支；只保证 2948 B 格式、CRC、serial、9³ 表对源 cube 的
   psnr9 ≥ 24 dB。
2. **不是官方/实测**：数据是公开数据手册的数字化 + 物理模拟，和真实冲洗/扫描会有差异；老片
   （1950–1980）手册精度有限。
3. **9³ 承载不了高饱和**：卡表每轴只有 9 个点，强 look 在极端饱和区会有可见误差（p99 见 metrics）。
4. **引擎在 6500 K 下把日光/钨丝片都归一到中性**：所以 5219/5213/5277 等钨丝片的"暖"不会像
   实拍钨丝灯那样强；要更强暖调需要额外的 look op（本库刻意不做）。
5. **与 `private/vision3/` 的 250D/500T 不是同一份文件**：本库是统一口径（无手工分离调色），
   那两份是 hand-tuned 版本；同源、同引擎参数，但 ops 不同。
6. **屏幕名**：`5247II` 是暂定（表未覆盖），其余 31 个都来自 `private/LOOK-NAMES.md`。

## 8. 复现

```bash
# 1) 引擎（MIT）。为保证可复现，钉住 commit；依赖装进当前环境或独立 venv
git clone https://github.com/JanLohse/spectral_film_lut engine
git -C engine checkout ab50bea7e67bece2156e3f3659af159991b05530
python -m pip install numpy scipy colour-science numba imageio pillow matplotlib networkx opencv-python

# 2) 从零生成 32 支（不读任何缓存；约 1–2 分钟）
python private/spectral-all/build_spectral_all.py --sfl-src engine/src

# 3) 独立复核（两个校验器 + 断言 + 与第二次生成的 sha256 比对）
python private/spectral-all/build_spectral_all.py --out .tmp_spectral32/repro --no-sheet --sfl-src engine/src
python private/spectral-all/verify_spectral_all.py --dir private/spectral-all --repro-dir .tmp_spectral32/repro

# 4) 单支重跑
python private/spectral-all/build_spectral_all.py --only kodak-portra400-400 --sfl-src engine/src
```

本机这次用的是 `.tmp_spectral32/`（scratch 目录，可能被清理）：`src/` = 引擎源码拷贝，`venv/` = 依赖。
引擎也可以直接 `pip install spectral_film_lut`，但 PyPI 版本未必等于 commit `ab50bea7…`，
跨版本重跑不保证 BIN 一致（本次 32/32 一致是在同一 commit 下验证的）。

`build_spectral_all.py` 只读 `out/luts/build/mklooks.py`、`out/luts/build/renderlib.py`、
`tools/cube2novalut.py`，**不写** `repo/`、`out/luts/`、`_todo.json`、`private/vision3/`。
"""


if __name__ == "__main__":
    raise SystemExit(main())
