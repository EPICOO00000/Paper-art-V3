# Snail Studio

Interactive editor built on the two procedural generators in `../crumpled-paper/`
(`make_flat_crumple.py` graph paper + `linegen.py` pencil strokes, via
`make_crumpled_snail.py` templates).

Run it (binds `0.0.0.0:8004`):

```bash
python3 server.py   # then open http://localhost:8004/
```

## What you can do

- **Cut-out form** — *Draw shape*: click points around any form, *Close shape* to cut
  it out of the crumpled graph paper; then drag the dots in *Shape points* mode to
  refine. *Load snail preset* loads the v2 snail silhouette + its template lines.
- **Draw paths for lines** — *Draw line*: sketch freehand; on release the points are
  sent to `linegen.render_stroke` on the server and come back as a grainy pastel
  pencil stroke. Width slider + line seed per session (each stroke derives its own
  seed). Undo / clear lines, clear outline.
- **Different seeds** — paper seed 🎲 re-generates the crumple→flatten×3 graph sheet
  (flat engine by default, heavy available, graph grid toggleable); line seed 🎲
  re-rolls line grain for subsequent strokes.
- **Colour part of the paper** — *Colour brush* paints a transparent colour mask
  (colour + brush size + opacity), clipped to your cut-out shape; *Fill shape with
  colour* floods the whole shape at the chosen opacity; *Erase colour* removes mask
  paint. Colour sits under the pencil lines.
- **Export PNG** — composites background + cut-out paper + colour mask + outline +
  lines at 1440×1080 and downloads `snail-cutout.png`.

## API (same-origin, used by the page)

- `GET /api/paper?seed=101&engine=flat&graph=1` — crumpled (graph) paper PNG
- `GET /api/snail-mask` — preset snail silhouette alpha PNG
- `GET /api/snail-paths` — preset snail line paths (JSON: name/width/points)
- `POST /api/stroke` `{points, width, seed, dark}` — linegen pencil-stroke PNG

Note: opening `index.html` as a plain file won't work — the page fetches the API
relative to its own origin, so serve it through `server.py` (the live preview does).
