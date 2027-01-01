# 🐌 Snail Studio

Cut-out shapes from **crumpled graph paper** with **pencil-line paths** — an
interactive web editor backed by two procedural generators:

- `crumpled-paper/make_flat_crumple.py` — latest paper engine: crumple → flatten ×3,
  printed graph grid warped by the relief (`make_heavy_crumple.py` also included)
- `crumpled-paper/linegen.py` — input a path, output a grainy pastel pencil stroke
  following it
- `crumpled-paper/make_crumpled_snail.py` — combines both into the preset snail
  (chosen shape + chosen line paths, procedural textures per seed)

## Easiest start (double-click)

1. Double-click `start.bat` (Windows) or `start.sh` / `start.command` (macOS/Linux)
   — a server window opens; leave it open. (On macOS/Linux, if `start.sh` won't run
   after unzipping, run `chmod +x start.sh` once. First time only:
   `pip install -r requirements.txt`.)
2. Double-click `starthere.html` — it detects the server and gives you the
   **Open Snail Studio** button (or tick "open automatically").

## Run the studio manually

```bash
pip install -r requirements.txt
cd snail-studio
python3 server.py        # http://localhost:8004/
```

> **Important:** open the studio through the server (`http://localhost:8004/` or
> `starthere.html`), **not** by opening `snail-studio/index.html` as a file.
> The page fetches paper/line generation from its own server (`api/paper`,
> `api/stroke`); a raw file page has no server behind it and will report
> "Paper failed (failed to load api/paper…)". The studio page now health-checks
> the API on load and shows a banner explaining this if opened the wrong way.

In the studio you can:

- **Cut out a form** — click points in *Draw shape*, *Close shape*, then drag the
  dots to refine; the crumpled graph paper is clipped inside your shape (or load the
  snail preset).
- **Draw paths for lines** — sketch freehand in *Draw line*; the server renders it
  with `linegen` as a real pencil stroke.
- **Use different seeds** — 🎲 re-rolls the paper crumple and the pencil grain
  independently.
- **Colour the paper** — paint a transparent colour mask (colour + brush + opacity)
  over any part of the cut-out, fill the whole shape, or erase; export the result
  as a 1440×1080 PNG.

## Layout

```
starthere.html    launcher page (double-click; detects the server, opens the studio)
start.bat/.sh/.command  one-double-click server launchers
snail-studio/     the web app (index.html + server.py, port 8004)
crumpled-paper/   the procedural generators (paper engines, linegen, snail)
examples/         sample outputs (graph sheet, snail variants, line style match)
```

See `snail-studio/README.md` for the API and `crumpled-paper/README.md` for the
generators. Python ≥ 3.10; dependencies: numpy, scipy, Pillow.
