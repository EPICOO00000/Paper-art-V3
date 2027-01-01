#!/usr/bin/env python3
"""
Heavily crumpled paper — the one sheet, done in real 3D relief.

A heightfield built from:
  - a connected crease network (valleys/ridges, depth tapering along folds)
  - large domes & dents (kept gentle — no big dark blotches)
  - LOTS of small crumples around them: 80 small bumps/dents, 40 short
    micro-wrinkles, 85 cracks off crease nodes, fine mid texture
  - broad cockling undulation

Rendered from above: per-pixel normals -> lambert (light upper-left),
concavity AO, crease-core darkening, horizon cast shadows (kept soft so
the big forms stay light). Graph-paper lines (24px minor / 120px major +
margin frame) are warped by the crumple — stretched over domes, bunched
at folds — and live in the albedo so they shade with the relief.

Outputs (assets/): heavy_01..05.png (plain) + heavy_01..05_graph.png,
contact_5.png. Regenerate: python3 make_heavy_crumple.py
"""
import math
import os

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "assets")
os.makedirs(OUT, exist_ok=True)

W, H = 960, 720
X, Y = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))

CFG = dict(
    seed=23,
    tint=(240, 234, 220),
    # big structure (gentle now: smaller bump amp, shallower creases, raised floor)
    net_spacing=128, crease_depth=2.4, bumps=34, bump_amp=6.5,
    ridge_n=34, cockle_amp=1.5,
    # small crumples everywhere around the big ones
    small_bumps=80, small_amp=1.7, micro_ridges=40, crack_n=85, mid_amp=0.4,
    # relief + light (soft shadows / high ambient => nothing renders near-black)
    exagg=1.65, light_xy=(-1, -1), light_elev=50, ambient=0.44,
    ao_scale=2.0, ao_strength=0.40, clip_lo=-12, clip_hi=9,
    # graph warp
    warp_noise=4.5, warp_grad=0.45, warp_pull=0.18,
    # graph print
    graph_color=(100, 126, 165), graph_minor=24, graph_major=120, graph_strength=0.9,
)


# ---------------------------------------------------------------- noise ---
def value_noise(rng, w, h, scale):
    gh = int(h / scale) + 2
    gw = int(w / scale) + 2
    g = rng.normal(0, 1, (gh, gw)).astype(np.float32)
    z = ndimage.zoom(g, (h / gh, w / gw), order=1)
    out = np.zeros((h, w), np.float32)
    hh, ww = min(h, z.shape[0]), min(w, z.shape[1])
    out[:hh, :ww] = z[:hh, :ww]
    if hh < h:
        out[hh:, :] = out[hh - 1:hh, :]
    if ww < w:
        out[:, ww:] = out[:, ww - 1:ww]
    return out


# ------------------------------------------------------------ crease net ---
def fold_network(rng, w, h, spacing):
    """Connected crease network: jittered-grid nodes joined to nearest
    neighbours with slightly bent straight segments."""
    pts = []
    nx = int(w / spacing) + 2
    ny = int(h / spacing) + 2
    for gyi in range(ny):
        for gxi in range(nx):
            x = min(max((gxi + 0.5) * spacing + rng.normal(0, spacing * 0.20), 4), w - 5)
            y = min(max((gyi + 0.5) * spacing + rng.normal(0, spacing * 0.20), 4), h - 5)
            pts.append((x, y))
    pts = np.array(pts)
    tree = cKDTree(pts)
    _, idx = tree.query(pts, k=4)
    edges = set()
    for i, row in enumerate(idx[:, 1:3]):
        for j in row:
            edges.add(tuple(sorted((i, int(j)))))
    segs = []
    for i, j in edges:
        ax, ay = pts[i]
        bx, by = pts[j]
        vx, vy = bx - ax, by - ay
        ln = math.hypot(vx, vy) or 1.0
        off = rng.normal(0, spacing * 0.035)
        mx = min(max((ax + bx) / 2 - vy / ln * off, 2), w - 3)
        my = min(max((ay + by) / 2 + vx / ln * off, 2), h - 3)
        segs.append((ax, ay, mx, my))
        segs.append((mx, my, bx, by))
    return segs, pts


def add_bump(Hh, cx, cy, ang, sx, sy, amp):
    ca, sa = math.cos(ang), math.sin(ang)
    dx, dy = X - cx, Y - cy
    xr = dx * ca + dy * sa
    yr = -dx * sa + dy * ca
    Hh += amp * np.exp(-0.5 * ((xr / sx) ** 2 + (yr / sy) ** 2))


# ------------------------------------------------------------- heightfield ---
def build_height(rng, cfg):
    Hh = np.zeros((H, W), np.float32)
    Hh += cfg["cockle_amp"] * value_noise(rng, W, H, 95)
    Hh += 0.45 * value_noise(rng, W, H, 36)

    # big domes & dents (gentle)
    for _ in range(cfg["bumps"]):
        sx = rng.uniform(90, 320)
        add_bump(Hh, rng.uniform(0, W), rng.uniform(0, H), rng.uniform(0, math.pi),
                 sx, sx * rng.uniform(0.4, 1.0), rng.normal(0, cfg["bump_amp"]))

    # many SMALL domes/dents scattered around (own rng: big composition unchanged)
    rng_s = np.random.default_rng(cfg["seed"] * 7 + 1)
    for _ in range(cfg["small_bumps"]):
        sx = rng_s.uniform(20, 70)
        add_bump(Hh, rng_s.uniform(0, W), rng_s.uniform(0, H), rng_s.uniform(0, math.pi),
                 sx, sx * rng_s.uniform(0.45, 1.0), rng_s.normal(0, cfg["small_amp"]))

    # fine texture
    Hh += cfg["mid_amp"] * value_noise(rng, W, H, 15)

    # segment list: (ax, ay, bx, by, amp, sigma)
    segs = []
    net, nodes = fold_network(rng, W, H, cfg["net_spacing"])
    for ax, ay, bx, by in net:
        depth = cfg["crease_depth"] * rng.uniform(0.55, 1.25)
        if rng.random() < 0.22:      # ridge instead of valley
            segs.append((ax, ay, bx, by, depth * 0.55, 3.4))
        else:
            segs.append((ax, ay, bx, by, -depth, 3.0))
    # elongated smooth wrinkles
    for _ in range(cfg["ridge_n"]):
        ax, ay = rng.uniform(0, W), rng.uniform(0, H)
        ang = rng.uniform(0, 2 * math.pi)
        ln = rng.uniform(130, 430)
        bx = min(max(ax + math.cos(ang) * ln, 2), W - 3)
        by = min(max(ay + math.sin(ang) * ln, 2), H - 3)
        amp = rng.normal(0, 1) * rng.uniform(1.6, 4.2)
        segs.append((ax, ay, bx, by, amp, rng.uniform(6, 16)))
    # short cracks off network nodes
    for _ in range(cfg["crack_n"]):
        ax, ay = nodes[rng.integers(len(nodes))]
        ang = rng.uniform(0, 2 * math.pi)
        ln = rng.uniform(30, 95)
        bx = min(max(ax + math.cos(ang) * ln, 4), W - 5)
        by = min(max(ay + math.sin(ang) * ln, 4), H - 5)
        segs.append((ax, ay, bx, by, -cfg["crease_depth"] * rng.uniform(0.35, 0.6), 2.6))
    # short micro-wrinkles anywhere (own rng)
    rng_m = np.random.default_rng(cfg["seed"] * 13 + 5)
    for _ in range(cfg["micro_ridges"]):
        ax, ay = rng_m.uniform(0, W), rng_m.uniform(0, H)
        ang = rng_m.uniform(0, 2 * math.pi)
        ln = rng_m.uniform(35, 120)
        bx = min(max(ax + math.cos(ang) * ln, 2), W - 3)
        by = min(max(ay + math.sin(ang) * ln, 2), H - 3)
        amp = rng_m.normal(0, 1) * rng_m.uniform(0.9, 2.0)
        segs.append((ax, ay, bx, by, amp, rng_m.uniform(2.4, 4.0)))

    mind2 = np.full((H, W), 1e12, np.float32)
    near_x = X.copy()
    near_y = Y.copy()
    for ax, ay, bx, by, amp, sigma in segs:
        pad = 4.5 * sigma + 3
        x0 = int(max(0, math.floor(min(ax, bx) - pad)))
        x1 = int(min(W, math.ceil(max(ax, bx) + pad) + 1))
        y0 = int(max(0, math.floor(min(ay, by) - pad)))
        y1 = int(min(H, math.ceil(max(ay, by) + pad) + 1))
        if x1 <= x0 or y1 <= y0:
            continue
        Xs = X[y0:y1, x0:x1]
        Ys = Y[y0:y1, x0:x1]
        vx, vy = bx - ax, by - ay
        l2 = vx * vx + vy * vy or 1.0
        t = np.clip(((Xs - ax) * vx + (Ys - ay) * vy) / l2, 0, 1)
        px_ = ax + t * vx
        py_ = ay + t * vy
        d2 = (Xs - px_) ** 2 + (Ys - py_) ** 2
        taper = 0.25 + 0.75 * np.clip(np.sin(np.pi * t), 0, None) ** 0.55
        wob = 0.90 + 0.10 * np.sin(t * math.pi * rng.uniform(1.0, 2.6) + rng.uniform(0, 6.28))
        Hh[y0:y1, x0:x1] += amp * taper * wob * np.exp(-d2 / (2 * sigma * sigma))
        m = mind2[y0:y1, x0:x1]
        upd = d2 < m
        if upd.any():
            m[upd] = d2[upd]
            nxv = near_x[y0:y1, x0:x1]
            nyv = near_y[y0:y1, x0:x1]
            nxv[upd] = px_[upd]
            nyv[upd] = py_[upd]

    Hh = ndimage.gaussian_filter(Hh, 0.7)
    Hh = np.clip(Hh, cfg["clip_lo"], cfg["clip_hi"])
    return Hh, np.sqrt(mind2), near_x, near_y


# ------------------------------------------------------------------ warp ---
def warp_field(rng, Hh, near_x, near_y, mind, cfg):
    Hb = ndimage.gaussian_filter(Hh, 7)
    gy, gx = np.gradient(Hb)
    dx = cfg["warp_noise"] * value_noise(rng, W, H, 150) - cfg["warp_grad"] * gx * 14.0
    dy = cfg["warp_noise"] * value_noise(rng, W, H, 150) - cfg["warp_grad"] * gy * 14.0
    frac = cfg["warp_pull"] * np.exp(-mind / 26.0)
    dx += (near_x - X) * frac
    dy += (near_y - Y) * frac
    dx = ndimage.gaussian_filter(dx, 2.5)
    dy = ndimage.gaussian_filter(dy, 2.5)
    return dx, dy


# ----------------------------------------------------------------- albedo ---
def line_dist(coord, s):
    return np.abs(coord / s - np.round(coord / s)) * s


def build_albedo(rng, cfg, dx, dy, graph):
    tint = np.array(cfg["tint"], np.float32)
    alb = np.tile(tint, (H, W, 1)).astype(np.float32)
    fibre = 1.0 + 0.016 * value_noise(rng, W, H, 3) + 0.010 * value_noise(rng, W, H, 9)
    alb *= fibre[..., None]

    if graph:
        SS = 3
        u = ndimage.zoom(X - dx, SS, order=1)
        v = ndimage.zoom(Y - dy, SS, order=1)
        minor = cfg["graph_minor"]
        major = cfg["graph_major"]
        dmin = np.minimum(line_dist(u, minor), line_dist(v, minor))
        m_minor = np.exp(-(dmin / 1.5) ** 2)
        del dmin
        dmaj = np.minimum(line_dist(u, major), line_dist(v, major))
        m_major = np.exp(-(dmaj / 1.9) ** 2)
        del dmaj
        de = np.minimum(np.minimum(u, W - u), np.minimum(v, H - v))
        del u, v
        m_rect = np.exp(-((de - 26) / 1.6) ** 2)
        del de
        f = np.clip(0.34 * m_minor + 0.58 * m_major + 0.85 * m_rect, 0, 1) * cfg["graph_strength"]
        del m_minor, m_major, m_rect
        f = ndimage.zoom(f, 1.0 / SS, order=1)[:H, :W]
        if f.shape != (H, W):
            tmp = np.zeros((H, W), np.float32)
            tmp[:f.shape[0], :f.shape[1]] = f
            f = tmp
        linecol = np.array(cfg["graph_color"], np.float32)
        alb = alb * (1 - f[..., None]) + linecol * f[..., None]
    return alb


# ---------------------------------------------------------------- shading ---
def horizon_shadow(He, lx, ly, elev_rad):
    occ = np.zeros((H, W), np.float32)
    for dist in range(3, 150, 3):
        sx = X + lx * dist
        sy = Y + ly * dist
        Hs = ndimage.map_coordinates(He, [sy, sx], order=1, mode="nearest")
        ang = np.arctan2(Hs - He, dist)
        np.maximum(occ, ang, out=occ)
    f = np.clip((elev_rad - occ) / 0.12, 0, 1)
    return ndimage.gaussian_filter(f, 1.0)


def shade_height(Hh, mind, cfg):
    He = Hh * cfg["exagg"]
    gy, gx = np.gradient(He)
    nx, ny, nz = -gx, -gy, np.ones_like(gx)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny, nz = nx / norm, ny / norm, nz / norm

    lx, ly = cfg["light_xy"]
    llen = math.hypot(lx, ly)
    lx, ly = lx / llen, ly / llen
    elev = math.radians(cfg["light_elev"])
    Lx, Ly, Lz = math.cos(elev) * lx, math.cos(elev) * ly, math.sin(elev)

    diffuse = np.clip(nx * Lx + ny * Ly + nz * Lz, 0, None)
    amb = cfg["ambient"]
    light = amb + (1 - amb) * diffuse

    Hb = ndimage.gaussian_filter(Hh, 10)
    conc = np.clip((Hb - Hh) / cfg["ao_scale"], 0, 1)
    ao = 1 - cfg["ao_strength"] * conc
    ao *= 1 - 0.10 * np.exp(-(mind ** 2) / (2 * 1.6 ** 2))

    sh = horizon_shadow(He, lx, ly, elev)
    light *= 0.62 + 0.38 * sh          # soft cast shadows: big forms stay light
    light *= ao

    light = np.clip(light / np.median(light) * 0.97, 0.13, 1.12)
    return light


# ------------------------------------------------------------------- main ---
SEEDS = [23, 41, 67, 89, 103]


def render_one(cfg, tag):
    rng = np.random.default_rng(cfg["seed"])
    Hh, mind, near_x, near_y = build_height(rng, cfg)
    dx, dy = warp_field(rng, Hh, near_x, near_y, mind, cfg)
    light = shade_height(Hh, mind, cfg)

    alb_plain = build_albedo(rng, cfg, dx, dy, graph=False)
    Image.fromarray(np.clip(alb_plain * light[..., None], 0, 255).astype(np.uint8)) \
        .save(os.path.join(OUT, f"heavy_{tag}.png"))

    alb_g = build_albedo(rng, cfg, dx, dy, graph=True)
    img_g = Image.fromarray(np.clip(alb_g * light[..., None], 0, 255).astype(np.uint8))
    img_g.save(os.path.join(OUT, f"heavy_{tag}_graph.png"))
    print(f"heavy_{tag} (seed {cfg['seed']}): relief [{Hh.min():.1f}, {Hh.max():.1f}] "
          f"warp max {np.hypot(dx, dy).max():.1f}px")
    return img_g


def main():
    import time
    t0 = time.time()
    imgs = []
    for i, seed in enumerate(SEEDS, 1):
        cfg = dict(CFG, seed=seed)
        imgs.append(render_one(cfg, f"{i:02d}"))

    # contact sheet of the 5 graph versions (3 + 2)
    tw, th = 480, 360
    sheet = Image.new("RGB", (tw * 3 + 32, th * 2 + 24), (24, 20, 36))
    for i, im in enumerate(imgs):
        t = im.resize((tw, th), Image.LANCZOS)
        sheet.paste(t, (8 + (i % 3) * (tw + 8), 8 + (i // 3) * (th + 8)))
    sheet.save(os.path.join(OUT, "contact_5.png"))
    print(f"done {len(imgs)} sheets in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
