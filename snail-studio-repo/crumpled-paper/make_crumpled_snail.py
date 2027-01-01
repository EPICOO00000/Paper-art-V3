#!/usr/bin/env python3
"""
Crumpled-paper snail: a CHOSEN snail shape + CHOSEN pencil-line paths,
with BOTH textures generated procedurally per seed.

  - shape  : fixed hand-chosen silhouette (body/foot, raised head, eye
             stalks, shell dome) in BODY_FRAC / SHELL / STALKS below
  - lines  : fixed hand-chosen paths (outline, shell rim + spiral,
             body contour lines, neck curve, stalk centres, eyes)
             (LINE_PATHS + shell/stalk paths) rendered with linegen (pastel pencil style,
             direction-aware width) at a per-variant seed
  - paper  : crumpled GRAPH-paper texture rendered fresh per variant by
             the latest flat engine (crumple -> flatten x3, printed grid
             warped by the relief; --engine heavy for the heavy engine,
             --no-graph for the plain texture), clipped inside the
             silhouette so the grid runs continuously across shell+body

Only the seeds change between variants: paper seed (crumple) + line seed
(grain/wobble/speckle). Regen:
    python3 make_crumpled_snail.py                 # 3 seed variants
    python3 make_crumpled_snail.py --seeds 101     # one variant
    python3 make_crumpled_snail.py --engine heavy --seeds 23 41
    python3 make_crumpled_snail.py --no-graph --seeds 101
Outputs (v2 design): assets_snail/snail2_XX.png + contact_snail2.png
(v1 design files snail_01..03 / contact_snail.png are kept for comparison)
Design v2: tilted shell with a true whorl spiral, shaped head with
gentle chin/throat and mouth curve, stalk edge-lines and ringed eye
bulbs, sweeping body fold lines -- all over the warped graph grid.
"""
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import linegen  # pencil-line generator

OUT = os.path.join(HERE, "assets_snail")
os.makedirs(OUT, exist_ok=True)

W, H = 1440, 1080
BG = (252, 250, 246)

# ------------------------------------------------------------ chosen shape --
# Body silhouette (closed loop, clockwise from the tail tip), fractions
# of (W, H). Snail faces right: flat foot along the bottom, raised head
# at the front-right, pointed tail at the left.
BODY_FRAC = [
    (0.062, 0.735),  # tail tip, low and pointed
    (0.105, 0.665),  # upper tail edge sweeping up to the shell
    (0.165, 0.595),
    (0.275, 0.515),  # back under the shell
    (0.430, 0.475),
    (0.575, 0.470),
    (0.685, 0.470),  # shoulder dip before the neck
    (0.760, 0.430),  # neck back rising (concave: head reads separate)
    (0.795, 0.365),
    (0.825, 0.285),  # back of head
    (0.845, 0.262),  # crown (broad, flattened top)
    (0.888, 0.260),
    (0.905, 0.285),  # forehead bulge
    (0.925, 0.380),  # snout front
    (0.920, 0.520),  # mouth front
    (0.908, 0.615),  # chin (gentle, no bite-like notch)
    (0.922, 0.740),  # throat
    (0.940, 0.820),  # front toe top
    (0.905, 0.875),  # foot front-bottom corner
    (0.650, 0.885),  # foot bottom (long, nearly flat, slight wave)
    (0.380, 0.875),
    (0.185, 0.850),
    (0.102, 0.805),  # tail underside
    (0.072, 0.775),
]

# Shell dome on the back, tilted forward: (centre_x, centre_y, radius_x,
# radius_y, tilt_degrees). The long axis slopes up toward the head.
SHELL = (0.380, 0.452, 0.228, 0.202, -12.0)

# Eye stalks: centre-line quadratic (base, control, bulb centre) + radii
STALKS = [
    dict(base=(0.842, 0.262), ctrl=(0.835, 0.165), tip=(0.855, 0.108),
         bulb_r=0.0165),  # back stalk (shorter, near-vertical)
    dict(base=(0.880, 0.258), ctrl=(0.915, 0.150), tip=(0.955, 0.095),
         bulb_r=0.0185),  # front stalk (taller, leaning forward)
]

# ------------------------------------------------------------- chosen lines --
# Sparse paths (Catmull-Rom smoothed by linegen): (name, points, width_px)
LINE_PATHS = [
    ("body_fold", [(0.115, 0.708), (0.300, 0.695), (0.500, 0.675),
                   (0.680, 0.642)], 9),
    ("foot_fringe", [(0.135, 0.815), (0.320, 0.835), (0.540, 0.830),
                     (0.755, 0.842), (0.875, 0.822)], 8),
    ("mouth", [(0.895, 0.555), (0.908, 0.590), (0.900, 0.625)], 6.5),
]


def px(fracs):
    return [(x * W, y * H) for x, y in fracs]


# --------------------------------------------------------------- splines -----
def closed_spline(pts, per_seg=28):
    """Dense closed Catmull-Rom through pts (px coords)."""
    P = np.array(pts, float)
    n = len(P)
    out = []
    for i in range(n):
        p0, p1, p2, p3 = P[i - 1], P[i], P[(i + 1) % n], P[(i + 2) % n]
        t = np.linspace(0, 1, per_seg, endpoint=False)[:, None]
        seg = 0.5 * ((2 * p1) + (-p0 + p2) * t +
                     (2 * p0 - 5 * p1 + 4 * p2 - p3) * t**2 +
                     (-p0 + 3 * p1 - 3 * p2 + p3) * t**3)
        out.extend(seg)
    out.append(P[0])
    return np.array(out, float)


def quad_curve(a, c, b, n=40):
    t = np.linspace(0, 1, n)[:, None]
    a, c, b = np.array(a, float), np.array(c, float), np.array(b, float)
    return (1 - t) ** 2 * a + 2 * (1 - t) * t * c + t**2 * b


def ellipse_pts(cx, cy, rx, ry, a0, turns, n=160, tilt=0.0, scale=1.0):
    a = a0 + np.linspace(0, turns * 2 * math.pi, n)
    lx = np.cos(a) * rx * scale
    ly = np.sin(a) * ry * scale
    ct, st = math.cos(tilt), math.sin(tilt)
    return np.stack([cx + lx * ct - ly * st, cy + lx * st + ly * ct], 1)


def shell_params():
    cx, cy, rx, ry, tilt_deg = SHELL
    return cx * W, cy * H, rx * W, ry * H, math.radians(tilt_deg)


def shell_spiral():
    """True whorl: a log-ish spiral wound around a centre offset toward
    the aperture (lower-right), whorl spacing shrinking inward -- not
    concentric rings. Starts at the lower-right lip, winds 2.8 turns."""
    cx, cy, rx, ry, tilt = shell_params()
    ct, st = math.cos(tilt), math.sin(tilt)

    def to_world(lx, ly):
        return np.stack([cx + lx * ct - ly * st, cy + lx * st + ly * ct], 1)

    sc = to_world(np.array([0.16 * rx]), np.array([0.14 * ry]))[0]  # spiral centre
    n = 240
    t = np.linspace(0, 1, n)
    ang = 0.65 + t * 2.8 * 2 * math.pi
    R = 0.10 + 0.82 * (1 - t) ** 1.35
    lx = np.cos(ang) * R * 0.85 * rx
    ly = np.sin(ang) * R * 0.85 * ry
    pts = to_world(lx, ly)
    # shift so the spiral is centred on sc instead of the shell centre
    pts = pts + (sc - np.array([cx, cy]))
    return pts


def split_at_shell(loop):
    """Split the body outline where it dives under the shell dome: the
    back segment inside the shell ellipse is dropped (the shell rim
    line covers that boundary), leaving [tail->shell entry] and
    [shell exit->head->foot->tail] open sub-paths."""
    cx, cy, rx, ry, tilt = shell_params()
    ct, st = math.cos(tilt), math.sin(tilt)
    dx = loop[:, 0] - cx
    dy = loop[:, 1] - cy
    lx = dx * ct + dy * st    # inverse-rotate into shell-local axes
    ly = -dx * st + dy * ct
    v = (lx / rx) ** 2 + (ly / ry) ** 2
    inside = v < 1.0
    trans = []
    for i in range(len(loop) - 1):
        if inside[i] != inside[i + 1]:
            t = (v[i] - 1.0) / (v[i] - v[i + 1])
            trans.append((i, loop[i] * (1 - t) + loop[i + 1] * t))
    if len(trans) != 2:
        return [loop]
    (i1, p1), (i2, p2) = trans
    seg_a = np.vstack([loop[:i1 + 1], p1])
    seg_b = np.vstack([p2, loop[i2 + 1:]])
    return [seg_a, seg_b]


# ----------------------------------------------------------------- masks -----
def mask_of(draw_fn, ss=3):
    m = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(m)
    draw_fn(d, ss)
    return m.resize((W, H), Image.LANCZOS)


def body_mask(ss=3):
    loop = closed_spline(px(BODY_FRAC))
    return mask_of(lambda d, s: d.polygon([(x * s, y * s) for x, y in loop], fill=255), ss), loop


def shell_mask(ss=3):
    cx, cy, rx, ry, tilt = shell_params()
    pts = ellipse_pts(cx, cy, rx, ry, 0.0, 1.0, n=180, tilt=tilt)
    return mask_of(lambda d, s: d.polygon([(x * s, y * s) for x, y in pts], fill=255), ss)


def stalk_masks(ss=3):
    """Filled tapered stalks + bulb circles. Returns (union mask, tips)."""
    m = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(m)
    tips = []
    edges = []
    for st in STALKS:
        base, ctrl, tip = px([st["base"]])[0], px([st["ctrl"]])[0], px([st["tip"]])[0]
        curve = quad_curve(base, ctrl, tip)
        tips.append(curve)
        tang = np.gradient(curve, axis=0)
        tl = np.hypot(tang[:, 0], tang[:, 1]) + 1e-9
        tang = tang / tl[:, None]
        norm = np.stack([-tang[:, 1], tang[:, 0]], 1)
        hw = np.linspace(0.0135 * W, 0.0090 * W, len(curve))  # half-width taper
        left = curve + norm * hw[:, None]
        right = curve - norm * hw[:, None]
        i0, i1 = int(len(curve) * 0.04), int(len(curve) * 0.96)
        edges.append(left[i0:i1])
        edges.append(right[i0:i1])
        poly = [(x * ss, y * ss) for x, y in np.vstack([left, right[::-1]])]
        d.polygon(poly, fill=255)
        r = st["bulb_r"] * W * ss
        tx, ty = tip[0] * ss, tip[1] * ss
        d.ellipse([tx - r, ty - r, tx + r, ty + r], fill=255)
    return m.resize((W, H), Image.LANCZOS), tips, edges


# ------------------------------------------------------------- paper fill ----
def paper_texture(engine_name, seed, graph=True):
    """Fresh crumpled-paper texture from the paper engines (native
    960x720), resized to the snail canvas.

    graph=True (default, the latest flat-engine look): the printed grid
    is rendered into the albedo warped by the crumple relief, slightly
    softened so the pencil lines stay dominant. The sheet's margin
    frame is cropped away (it would otherwise cross the silhouette)."""
    if engine_name == "heavy":
        import make_heavy_crumple as eng
    else:
        import make_flat_crumple as eng
    rng = np.random.default_rng(seed)
    cfg = dict(eng.CFG, seed=seed)
    if graph:
        cfg["graph_strength"] = 0.82
        cfg["graph_color"] = (112, 138, 172)
    Hh, mind, near_x, near_y = eng.build_height(rng, cfg)
    dx, dy = eng.warp_field(rng, Hh, near_x, near_y, mind, cfg)
    light = eng.shade_height(Hh, mind, cfg)
    alb = eng.build_albedo(rng, cfg, dx, dy, graph=graph)
    tex = np.clip(alb * light[..., None], 0, 255).astype(np.uint8)
    im = Image.fromarray(tex)
    w0, h0 = im.size
    # crop inside the margin frame (frame sits ~3% in from each edge)
    im = im.crop((int(w0 * 0.065), int(h0 * 0.065), int(w0 * 0.935), int(h0 * 0.935)))
    im = im.resize((W, H), Image.LANCZOS)
    arr = np.asarray(im).astype(np.float32)
    if graph:
        # keep the grid crisp; only melt the very finest crease scratches
        low = np.asarray(im.filter(ImageFilter.GaussianBlur(3))).astype(np.float32)
        out = low + 0.72 * (arr - low)
    else:
        # plain mode: broad shading only, thinnest crease lines tamed hard
        low = np.asarray(im.filter(ImageFilter.GaussianBlur(5))).astype(np.float32)
        out = low + 0.32 * (arr - low)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


# ------------------------------------------------------------------ snail ----
def render_snail(paper_seed, line_seed, engine="flat", graph=True):
    tex = paper_texture(engine, paper_seed, graph=graph)
    tex_arr = np.asarray(tex).astype(np.float32)

    bmask, loop = body_mask()
    smask = shell_mask()
    tmask, stalk_curves, stalk_edges = stalk_masks()
    allmask = np.maximum(np.maximum(np.asarray(bmask), np.asarray(smask)),
                         np.asarray(tmask))

    canvas = Image.new("RGBA", (W, H), BG + (255,))

    # soft cut-paper drop shadow
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh_arr = np.zeros((H, W, 4), np.float32)
    sh_arr[..., 0], sh_arr[..., 1], sh_arr[..., 2] = 122, 113, 96
    sh_arr[..., 3] = allmask.astype(np.float32) / 255.0 * 40
    sh = Image.fromarray(sh_arr.astype(np.uint8), "RGBA")
    sh = sh.filter(ImageFilter.GaussianBlur(7))
    canvas.alpha_composite(sh, (8, 12))

    def fill_with(arr_rgb, mask_img):
        im = Image.fromarray(np.clip(arr_rgb, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
        im.putalpha(mask_img)
        canvas.alpha_composite(im)

    # body + stalks: plain crumple texture
    fill_with(tex_arr, Image.fromarray(np.maximum(np.asarray(bmask),
                                                   np.asarray(tmask)).astype(np.uint8)))
    # shell: same crumple sheet (graph grid runs straight through the
    # shell/body boundary), tinted just a touch warmer so the dome
    # separates from the body without breaking the sheet illusion
    shell_arr = tex_arr * np.array([1.03, 1.00, 0.96], np.float32)
    fill_with(shell_arr, smask)

    # ----- pencil lines (linegen), each with its own derived seed -----
    def draw(pts_dense, width, k, dark=1.0):
        im = linegen.render_stroke(np.array(pts_dense, float), (W, H),
                                   style=dict(width=width, dark=dark),
                                   seed=line_seed + 17 * k)
        canvas.alpha_composite(im)

    k = 0
    # sparse chosen paths (smoothed by linegen's Catmull-Rom)
    for _name, fracs, wd in LINE_PATHS:
        pts = linegen.catmull_rom(px(fracs), tension=0.5)
        draw(pts, wd, k); k += 1
    # stalk edge lines (both sides, tapering into the bulb)
    for epath in stalk_edges:
        draw(epath, 6, k, dark=0.9); k += 1
    # shell rim (seam tucked at the lower-right lip) + whorl spiral
    cx, cy, rx, ry, tilt = shell_params()
    draw(ellipse_pts(cx, cy, rx, ry, 0.55, 1.0, n=200, tilt=tilt), 13, k); k += 1
    draw(shell_spiral(), 12, k); k += 1
    # eye bulbs: ring outline + dot offset toward the front-top
    for st in STALKS:
        tx, ty = px([st["tip"]])[0]
        rr = st["bulb_r"] * W - 3
        ring = [(tx + rr * math.cos(a), ty + rr * math.sin(a))
                for a in np.linspace(-math.pi / 2, 3 * math.pi / 2, 36)]
        draw(ring, 5.5, k, dark=0.85); k += 1
        ex, ey = tx + 0.12 * rr, ty - 0.10 * rr
        r = 8.0
        eye = [(ex + r * math.cos(a), ey + r * math.sin(a))
               for a in np.linspace(0, 2 * math.pi, 24)]
        draw(eye, 11, k, dark=1.2); k += 1
    # body outline last, over the fill edge -- split where the back
    # dives under the shell (rim line covers that arc); sub-paths
    # pinch at the tail tip / shell rim crossings.
    for seg in split_at_shell(loop):
        draw(seg, 17, k); k += 1

    return canvas.convert("RGB")


# ------------------------------------------------------------------- main ----
def main():
    import argparse
    ap = argparse.ArgumentParser(description="Crumpled-paper snail generator")
    ap.add_argument("--seeds", nargs="+", type=int, default=[101, 202, 303],
                    help="paper seeds (line seed derives from each)")
    ap.add_argument("--engine", choices=["flat", "heavy"], default="flat")
    ap.add_argument("--graph", action=argparse.BooleanOptionalAction, default=True,
                    help="use the warped graph-paper albedo (default) / --no-graph for plain")
    args = ap.parse_args()

    imgs = []
    for i, seed in enumerate(args.seeds, 1):
        im = render_snail(seed, line_seed=seed * 100 + 7, engine=args.engine,
                          graph=args.graph)
        path = os.path.join(OUT, f"snail2_{i:02d}.png")
        im.save(path)
        imgs.append(im)
        print(f"snail2_{i:02d}.png  paper seed {seed}  line seed {seed * 100 + 7}  "
              f"engine {args.engine}  graph {args.graph}")

    tw, th = 720, 540
    sheet = Image.new("RGB", (tw, th * len(imgs) + 10 * (len(imgs) - 1)), BG)
    for i, im in enumerate(imgs):
        sheet.paste(im.resize((tw, th), Image.LANCZOS), (0, i * (th + 10)))
    sheet.save(os.path.join(OUT, "contact_snail2.png"))
    print("wrote contact_snail2.png", sheet.size)


if __name__ == "__main__":
    main()
