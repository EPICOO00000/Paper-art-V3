#!/usr/bin/env python3
"""
Snail Studio server: serves the editor page and the procedural engines.

Endpoints (same-origin, relative URLs from the page):
  GET  /api/health
  GET  /api/paper?seed=101&engine=flat&graph=1   -> crumpled graph-paper PNG
  GET  /api/snail-mask                            -> preset snail silhouette (alpha PNG)
  GET  /api/snail-paths                           -> preset snail line paths (JSON)
  POST /api/stroke  {points:[[x,y],...], width, seed, dark} -> pencil-stroke PNG

Run: python3 server.py   (listens on 0.0.0.0:8004)
"""
import io
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PAPER_DIR = os.path.join(os.path.dirname(HERE), "crumpled-paper")
sys.path.insert(0, PAPER_DIR)

import linegen
import make_crumpled_snail as snail

W, H = snail.W, snail.H
LOCK = threading.Lock()
paper_cache = {}
mask_bytes = None
paths_bytes = None


def png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_paper(seed, engine, graph):
    key = (seed, engine, graph)
    if key in paper_cache:
        return paper_cache[key]
    with LOCK:
        if key in paper_cache:
            return paper_cache[key]
        tex = snail.paper_texture(engine, seed, graph=graph)
        data = png_bytes(tex)
        if len(paper_cache) > 6:
            paper_cache.pop(next(iter(paper_cache)))
        paper_cache[key] = data
        return data


def get_mask():
    global mask_bytes
    if mask_bytes:
        return mask_bytes
    with LOCK:
        if mask_bytes:
            return mask_bytes
        bmask, _ = snail.body_mask()
        smask = snail.shell_mask()
        tmask, _, _ = snail.stalk_masks()
        am = np.maximum(np.maximum(np.asarray(bmask), np.asarray(smask)),
                        np.asarray(tmask))
        arr = np.zeros((H, W, 4), np.uint8)
        arr[..., 0] = arr[..., 1] = arr[..., 2] = 255
        arr[..., 3] = am
        mask_bytes = png_bytes(Image.fromarray(arr, "RGBA"))
        return mask_bytes


def get_paths():
    global paths_bytes
    if paths_bytes:
        return paths_bytes
    with LOCK:
        if paths_bytes:
            return paths_bytes

        def ds(pts, step):
            return [[round(float(x)), round(float(y))] for x, y in pts[::step]]

        out = []
        loop = snail.closed_spline(snail.px(snail.BODY_FRAC))
        out.append(dict(name="outline", width=17,
                        points=ds(loop, 4)))
        cx, cy, rx, ry, tilt = snail.shell_params()
        out.append(dict(name="shell_rim", width=13,
                        points=ds(snail.ellipse_pts(cx, cy, rx, ry, 0.55, 1.0,
                                                     n=200, tilt=tilt), 3)))
        out.append(dict(name="shell_spiral", width=12,
                        points=ds(snail.shell_spiral(), 3)))
        for name, fracs, wd in snail.LINE_PATHS:
            pts = linegen.catmull_rom(snail.px(fracs), tension=0.5)
            out.append(dict(name=name, width=wd, points=ds(pts, 3)))
        paths_bytes = json.dumps(out).encode()
        return paths_bytes


def smooth_freehand(pts):
    """Gentle moving-average for dense pointer paths, endpoints kept."""
    if len(pts) > 24:
        for _ in range(2):
            sm = pts.copy()
            sm[1:-1] = (pts[:-2] + 2 * pts[1:-1] + pts[2:]) / 4.0
            pts = sm
    if len(pts) >= 3:
        per = 10 if len(pts) > 40 else 48
        pts = linegen.catmull_rom(pts, tension=0.5, per_seg=per)
    return pts


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"{self.command} {self.path} - {fmt % args}", flush=True)

    def send_bytes(self, data, ctype, status=200):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        # allow the local-file launcher page (starthere.html, origin "null")
        # to poll /api/health from file://
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, status=200):
        self.send_bytes(json.dumps(obj).encode(), "application/json", status)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/api/health":
                self.send_json(dict(ok=True, canvas=[W, H]))
            elif u.path == "/api/paper":
                seed = int(q.get("seed", ["101"])[0])
                engine = q.get("engine", ["flat"])[0]
                if engine not in ("flat", "heavy"):
                    engine = "flat"
                graph = q.get("graph", ["1"])[0] not in ("0", "false", "False")
                self.send_bytes(get_paper(seed, engine, graph), "image/png")
            elif u.path == "/api/snail-mask":
                self.send_bytes(get_mask(), "image/png")
            elif u.path == "/api/snail-paths":
                self.send_bytes(get_paths(), "application/json")
            elif u.path in ("/", "/index.html"):
                with open(os.path.join(HERE, "index.html"), "rb") as f:
                    self.send_bytes(f.read(), "text/html; charset=utf-8")
            else:
                self.send_json(dict(error="not found"), 404)
        except Exception as e:  # noqa: BLE001 - report to client for debugging
            self.send_json(dict(error=str(e)), 500)

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/api/stroke":
            self.send_json(dict(error="not found"), 404)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n) or b"{}")
            pts = np.array(body["points"], float)
            if len(pts) < 2:
                raise ValueError("need at least 2 points")
            width = float(body.get("width", 14))
            seed = int(body.get("seed", 1))
            dark = float(body.get("dark", 1.0))
            pts = smooth_freehand(pts)
            im = linegen.render_stroke(pts, (W, H),
                                       style=dict(width=width, dark=dark),
                                       seed=seed)
            self.send_bytes(png_bytes(im), "image/png")
        except Exception as e:  # noqa: BLE001
            self.send_json(dict(error=str(e)), 400)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8004"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Snail Studio listening on 0.0.0.0:{port}", flush=True)
    srv.serve_forever()
