#!/usr/bin/env python3
"""
Pencil-line generator: input a path, output a graphite-pencil stroke
following it (style matched to a reference swoosh: tapered width, rough
feathered edges, speckled grain, uneven density, soft halo).

INPUT (any of):
  - points list:  [(x, y), ...]  smoothed with a Catmull-Rom spline
    (tension 0 = sharp polyline, 0.5 = default smooth curve)
  - SVG-style path string: "M 20 300 C 150 120, 320 90, 430 150 L 380 230 ..."
    commands M, L, C (cubic), Q (quadratic), Z; absolute or relative.

OUTPUT: RGBA PNG (transparent background) — composite it over paper,
or pass --bg image.png to render directly onto a background.

CLI:
  python3 linegen.py --path "M 24 259 C 200 175, 360 118, 452 116 L 372 205 ..." \
      --out out.png --size 1600x550 --seed 7
  python3 linegen.py --points "10,200 200,80 400,220 700,120" --out out.png
  python3 linegen.py --demo     # reference-style swoosh, tests, on-paper demo

Options: --width px | --grain 0..2 | --rough 0..2 | --dark 0.3..1.5 | --seed
"""
import math
import os
import re

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "assets_lines")
os.makedirs(OUT, exist_ok=True)

DEFAULT_STYLE = dict(
    width=None,          # px; None -> width_frac * canvas width
    width_frac=0.0128,
    color=(94, 94, 100),  # graphite grey, a touch lighter (pastel, not ink)
    grain=1.0,           # speckle strength
    rough=1.0,           # edge roughness
    dark=1.0,            # overall darkness multiplier
    taper_pow=0.85,      # width envelope power (fuller body, tapered tips)
    dir_vertical=0.62,   # width multiplier when travelling vertically
    dir_horizontal=1.18, # width multiplier when travelling horizontally
)


# ------------------------------------------------------------- path input ---
def _sample_segment(p0, p1, p2, p3, n=40):
    t = np.linspace(0, 1, n)[:, None]
    mt = 1 - t
    return (mt**3 * p0 + 3 * mt**2 * t * p1 + 3 * mt * t**2 * p2 + t**3 * p3)


def parse_dsl(dsl):
    """Parse an SVG-style path string (M/L/C/Q/Z, absolute or relative)
    into a dense polyline."""
    tokens = re.findall(r"[MLCQZmlcqz]|-?\d*\.?\d+(?:e-?\d+)?", dsl)
    pts = []
    cur = np.zeros(2)
    start = np.zeros(2)
    cmd = None
    i = 0

    def num():
        nonlocal i
        v = float(tokens[i]); i += 1; return v

    def pt(rel):
        p = np.array([num(), num()], float)
        return p + cur if rel else p

    while i < len(tokens):
        tok = tokens[i]
        if re.match(r"[MLCQZmlcqz]", tok):
            cmd = tok; i += 1
            if cmd in "Zz":
                if len(pts) and np.hypot(*(pts[-1] - start)) > 1e-6:
                    pts.append(start.copy())
                cur = start.copy()
                continue
        if cmd is None:
            raise ValueError("path must start with M/m")
        rel = cmd.islower()
        c = cmd.upper()
        if c == "M":
            cur = pt(rel); start = cur.copy(); pts.append(cur.copy())
            cmd = "l" if rel else "L"     # subsequent pairs are lineto
        elif c == "L":
            cur = pt(rel); pts.append(cur.copy())
        elif c == "C":
            p1 = pt(rel); p2 = pt(rel); p3 = pt(rel)
            seg = _sample_segment(cur, p1, p2, p3)
            pts.extend(seg[1:]); cur = p3
        elif c == "Q":
            p1 = pt(rel); p2 = pt(rel)
            # quadratic as cubic with control points at 2/3
            c1 = cur + (p1 - cur) * 2 / 3
            c2 = p2 + (p1 - p2) * 2 / 3
            seg = _sample_segment(cur, c1, c2, p2)
            pts.extend(seg[1:]); cur = p2
    return np.array(pts, float)


def catmull_rom(points, tension=0.5, per_seg=48):
    """Catmull-Rom spline through points. tension 0 -> straight polyline."""
    P = np.array(points, float)
    if tension <= 0 or len(P) < 3:
        return P
    ext = np.vstack([P[0], P, P[-1]])
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        t = np.linspace(0, 1, per_seg, endpoint=False)[:, None]
        seg = 0.5 * ((2 * p1) + (-p0 + p2) * t +
                     (2 * p0 - 5 * p1 + 4 * p2 - p3) * t**2 +
                     (-p0 + 3 * p1 - 3 * p2 + p3) * t**3)
        if tension < 0.5:
            lin = p1 + (p2 - p1) * t
            mix = tension / 0.5
            seg = lin * (1 - mix) + seg * mix
        out.extend(seg)
    out.append(P[-1])
    return np.array(out, float)


def resample(pts, step=2.0):
    """Resample a polyline at ~constant arc-length step."""
    d = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
    s = np.concatenate([[0], np.cumsum(d)])
    total = s[-1]
    if total < 1e-6:
        return pts, s
    ns = np.arange(0, total, step)
    ns = np.append(ns, total)
    x = np.interp(ns, s, pts[:, 0])
    y = np.interp(ns, s, pts[:, 1])
    return np.stack([x, y], 1), ns


# -------------------------------------------------------------- noise bits ---
def noise1d(rng, s, scale, amp=1.0):
    """Smooth 1-D value noise sampled at arc positions s."""
    smax = float(np.max(s)) if len(s) else 0.0
    n = int(smax / scale) + 3
    knots = rng.normal(0, 1, n)
    x = np.arange(n) * scale
    return amp * np.interp(s, x, knots)


def grain_field(rng, s, d, s_scale, d_scale, shape_s, shape_d):
    """Anisotropic 2-D value noise in (arc, normal) space."""
    g = rng.normal(0, 1, (shape_d, shape_s)).astype(np.float32)
    v = ndimage.map_coordinates(g, [d / d_scale, s / s_scale], order=1, mode="wrap")
    return np.clip(0.5 + v * 0.55, 0, 1)


# ------------------------------------------------------------ stroke core ---
def render_stroke(dense_pts, canvas_wh, style=None, seed=1):
    """Render a pencil stroke following dense_pts onto a transparent
    RGBA canvas of size canvas_wh=(W, H). Returns PIL Image."""
    st = dict(DEFAULT_STYLE)
    if style:
        st.update(style)
    rng = np.random.default_rng(seed)
    W, H = canvas_wh

    P, s_arc = resample(np.array(dense_pts, float), step=2.0)
    total = s_arc[-1]
    if total < 1e-6 or len(P) < 2:
        return Image.new("RGBA", (W, H), (0, 0, 0, 0))

    tang = np.gradient(P, axis=0)
    tl = np.hypot(tang[:, 0], tang[:, 1]) + 1e-9
    tang = tang / tl[:, None]
    norm = np.stack([-tang[:, 1], tang[:, 0]], 1)

    width_px = st["width"] if st["width"] else st["width_frac"] * W
    margin = int(width_px * 2.5 + 40)
    x0 = max(0, int(P[:, 0].min()) - margin); x1 = min(W, int(P[:, 0].max()) + margin + 1)
    y0 = max(0, int(P[:, 1].min()) - margin); y1 = min(H, int(P[:, 1].max()) + margin + 1)
    if x1 <= x0 or y1 <= y0:
        return Image.new("RGBA", (W, H), (0, 0, 0, 0))

    gx, gy = np.meshgrid(np.arange(x0, x1, dtype=np.float32),
                          np.arange(y0, y1, dtype=np.float32))
    tree = cKDTree(P)
    _, idx = tree.query(np.stack([gx.ravel(), gy.ravel()], 1))
    idx = idx.reshape(gx.shape)
    s = s_arc[idx]
    d = (gx - P[idx, 0]) * norm[idx, 0] + (gy - P[idx, 1]) * norm[idx, 1]

    t = s / total
    env = np.clip(np.sin(np.pi * np.clip(t, 0, 1)) * 1.9, 0, 1) ** st["taper_pow"]
    env = 0.12 + 0.88 * env
    wob = 0.80 + 0.42 * noise1d(rng, s, 120.0)
    half_w = 0.5 * width_px * env * np.clip(wob, 0.5, 1.25)
    center_off = noise1d(rng, s, 80.0) * width_px * 0.08 * st["rough"]
    half_w *= 1.0 + noise1d(rng, s, 55.0) * 0.10 * st["rough"]
    # flat-tool direction rule: wide when travelling horizontal, thin when vertical
    tx = np.abs(tang[idx, 0])
    dirf = st["dir_vertical"] + (st["dir_horizontal"] - st["dir_vertical"]) * tx ** 1.2
    half_w = half_w * dirf

    # endpoint caps: beyond the first/last sample the normal distance d
    # stays ~0 along the tangent, which would shoot a thin needle past
    # the path end -- fold the along-track overshoot into the distance
    # so the stroke really ends at the path endpoints (tapered cap).
    _vx = gx - P[idx, 0]
    _vy = gy - P[idx, 1]
    _proj = _vx * tang[idx, 0] + _vy * tang[idx, 1]
    _over = np.zeros_like(d)
    _m0 = idx == 0
    _m1 = idx == len(P) - 1
    _over[_m0] = np.clip(-_proj[_m0], 0, None)
    _over[_m1] = np.clip(_proj[_m1], 0, None)
    del _vx, _vy, _proj, _m0, _m1

    # soft core with feathered edge
    core = np.clip((half_w - np.sqrt((d - center_off) ** 2 + _over ** 2)) / 3.2 + 0.5, 0, 1)
    del _over

    # graphite grain: anisotropic noise stretched along the stroke
    gs = int(total / 2.0) + 8
    g1 = grain_field(rng, s, d, 3.4, 1.6, gs, 160)
    g2 = grain_field(rng, s, d, 1.4, 0.9, gs * 2, 220)
    grain = 0.62 * g1 + 0.38 * g2
    grain_alpha = np.clip((1.25 * grain - 0.10) * (0.55 + 0.45 * st["grain"]) *
                          (0.6 + 0.4 * st["grain"]), 0, 1)
    del g1, g2, grain

    dens = np.clip(0.88 + 0.28 * noise1d(rng, s, 170.0), 0.48, 0.88)
    dens *= 0.80 + 0.20 * env
    dens *= st["dark"]

    A = core * grain_alpha * dens
    skip = grain_field(rng, s, d, 55.0, 5.0, gs, 64)
    A *= 0.75 + 0.25 * np.clip((skip - 0.18) * 1.8, 0, 1)
    del skip
    A = np.maximum(A, core * 0.40 * dens)  # faint floor: texture remains, blanks filled
    halo = ndimage.gaussian_filter(core, 4.0)
    A = np.maximum(A, halo * 0.20 * dens)
    fuzz = ndimage.gaussian_filter(core, 7.0)
    A = np.maximum(A, fuzz * 0.07 * dens)
    # stray graphite specks scattered through the halo band
    speck = grain_field(rng, s, d, 1.8, 1.1, gs * 2, 160)
    A = np.maximum(A, fuzz * np.clip((speck - 0.93) * 9.0, 0, 1) * 0.45 * dens)
    del speck
    fuzz_w = ndimage.gaussian_filter(core, 14.0)
    A = np.maximum(A, fuzz_w * 0.06 * dens)
    fuzz_xl = ndimage.gaussian_filter(core, 17.0)
    speck2 = grain_field(rng, s, d, 2.2, 1.4, gs * 2, 160)
    A = np.maximum(A, fuzz_xl * np.clip((speck2 - 0.88) * 8.0, 0, 1) * 0.50 * dens)
    del speck2, fuzz_w, fuzz_xl
    A = ndimage.gaussian_filter(A, 0.9)   # pastel melt: powder settles into the paper
    # post-pass: uniform powder tooth over the whole stroke (evens out patchy
    # roughness, dusts over any remaining blank flecks inside)
    # elongated dash-blobs: long along the stroke direction, thin across it
    tooth_big = grain_field(rng, s, d, 11.0, 3.0, gs, 128)
    tooth_fine = grain_field(rng, s, d, 4.0, 1.5, gs, 192)
    tooth = 0.55 * tooth_big + 0.45 * tooth_fine
    del tooth_big, tooth_fine
    tooth = np.clip((tooth - 0.5) * 2.5 + 0.5, 0, 1)   # hard white/black zoning
    A *= 0.52 + 1.15 * tooth
    A += core * 0.12 * tooth * dens
    del tooth
    A = ndimage.gaussian_filter(A, 0.5)
    A = np.clip(A, 0, 1)

    shade = np.clip(0.82 + 0.36 * grain_field(rng, s, d, 7.0, 2.5, gs, 96), 0.6, 1.2)
    col = np.array(st["color"], np.float32) / 255.0
    rgba = np.zeros((H, W, 4), np.float32)
    for c in range(3):
        rgba[y0:y1, x0:x1, c] = col[c] * shade
    rgba[y0:y1, x0:x1, 3] = A
    return Image.fromarray((np.clip(rgba, 0, 1) * 255).astype(np.uint8), "RGBA")


def generate(source, canvas_wh, tension=0.5, style=None, seed=1):
    """Path (DSL string or point list) -> RGBA pencil-stroke image."""
    if isinstance(source, str):
        pts = parse_dsl(source)
    else:
        pts = catmull_rom(source, tension=tension)
    return render_stroke(pts, canvas_wh, style=style, seed=seed)


# ------------------------------------------------------------------- demo ---
SWOOSH_FRAC = [
    (0.015, 0.74), (0.10, 0.55), (0.22, 0.42), (0.375, 0.335),
    (0.305, 0.475), (0.45, 0.44), (0.58, 0.40), (0.66, 0.435),
    (0.70, 0.375), (0.74, 0.46), (0.82, 0.40), (0.985, 0.325),
]


def _frac_points(fracs, wh):
    W, H = wh
    return [(x * W, y * H) for x, y in fracs]


def demo():
    Wd, Hd = 1600, 551
    swoosh = generate(_frac_points(SWOOSH_FRAC, (Wd, Hd)), (Wd, Hd), tension=0.35, seed=7)
    swoosh.save(os.path.join(OUT, "swoosh.png"))
    print("swoosh.png")

    # side-by-side with the reference
    ref_path = "/home/user/uploads/image-1.png"
    if os.path.exists(ref_path):
        ref = Image.open(ref_path).convert("RGB").resize((Wd, Hd), Image.LANCZOS)
        comp = Image.new("RGB", (Wd, Hd * 2 + 12), (24, 20, 36))
        comp.paste(ref, (0, 0))
        white = Image.new("RGBA", (Wd, Hd), (255, 255, 255, 255))
        white.alpha_composite(swoosh)
        comp.paste(white.convert("RGB"), (0, Hd + 12))
        comp.save(os.path.join(OUT, "compare.png"))
        print("compare.png (top: reference, bottom: generated)")

    # path-following tests
    tests = []
    sine = [(20 + i * 8, 100 + 55 * math.sin(i * 8 / 110.0)) for i in range(86)]
    tests.append(("sine wave", sine, 0.5))
    spiral = [(360 + (8 + i * 1.4) * math.cos(i * 0.16), 100 + (8 + i * 1.4) * math.sin(i * 0.16))
              for i in range(60)]
    tests.append(("spiral", spiral, 0.5))
    zig = [(30, 165), (170, 35), (310, 165), (450, 35), (590, 165), (690, 70)]
    tests.append(("sharp zigzag", zig, 0.12))
    loopty = "M 40 150 C 160 20, 330 30, 320 110 C 312 175, 200 165, 230 95 C 260 25, 470 60, 680 150"
    tests.append(("loop curve (DSL)", loopty, 0.5))

    sheet = Image.new("RGBA", (720, 200 * len(tests) + 12 * (len(tests) - 1)), (255, 255, 255, 255))
    for i, (name, src, ten) in enumerate(tests):
        im = generate(src, (720, 200), tension=ten, seed=3 + i)
        sheet.alpha_composite(im, (0, i * 212))
        print(f"test {i+1}: {name}")
    sheet.convert("RGB").save(os.path.join(OUT, "tests.png"))
    print("tests.png")

    # on-paper demo: swoosh drawn on a flat-engine sheet
    paper_path = os.path.join(HERE, "assets", "flat_01.png")
    if os.path.exists(paper_path):
        paper = Image.open(paper_path).convert("RGBA")
        line = generate(_frac_points(SWOOSH_FRAC, paper.size), paper.size, tension=0.35, seed=11)
        paper.alpha_composite(line)
        paper.convert("RGB").save(os.path.join(OUT, "on_paper.png"))
        print("on_paper.png")


# -------------------------------------------------------------------- CLI ---
def main():
    import argparse
    ap = argparse.ArgumentParser(description="Pencil-line generator")
    ap.add_argument("--path", help='SVG-style path, e.g. "M 10 100 C 200 20, 300 180, 500 100"')
    ap.add_argument("--points", help='point list "x,y x,y x,y" (Catmull-Rom smoothed)')
    ap.add_argument("--tension", type=float, default=0.5)
    ap.add_argument("--size", default=None, help="canvas WxH (default: from --bg or path bbox)")
    ap.add_argument("--out", default=os.path.join(OUT, "line.png"))
    ap.add_argument("--bg", default=None, help="background image to composite onto")
    ap.add_argument("--width", type=float, default=None, help="stroke width px")
    ap.add_argument("--grain", type=float, default=1.0)
    ap.add_argument("--rough", type=float, default=1.0)
    ap.add_argument("--dark", type=float, default=1.0)
    ap.add_argument("--vthin", type=float, default=0.62, help="width multiplier travelling vertically")
    ap.add_argument("--hthick", type=float, default=1.18, help="width multiplier travelling horizontally")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--demo", action="store_true")
    args = ap.parse_args()

    if args.demo:
        demo()
        return

    if args.path:
        pts = parse_dsl(args.path)
        src = pts
        use_tension = False
    elif args.points:
        src = [tuple(float(v) for v in p.split(",")) for p in args.points.split()]
        use_tension = True
    else:
        ap.error("give --path, --points or --demo")

    bg = Image.open(args.bg).convert("RGBA") if args.bg else None
    if args.size:
        W, H = (int(v) for v in args.size.lower().split("x"))
    elif bg:
        W, H = bg.size
    else:
        P = np.array(src, float)
        W = int(P[:, 0].max()) + 60
        H = int(P[:, 1].max()) + 60

    style = dict(width=args.width, grain=args.grain, rough=args.rough, dark=args.dark,
               dir_vertical=args.vthin, dir_horizontal=args.hthick)
    if use_tension:
        im = generate(src, (W, H), tension=args.tension, style=style, seed=args.seed)
    else:
        im = render_stroke(src, (W, H), style=style, seed=args.seed)

    if bg:
        bg.alpha_composite(im)
        im = bg
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    im.save(args.out)
    print(f"wrote {args.out} ({im.size[0]}x{im.size[1]})")


if __name__ == "__main__":
    main()
