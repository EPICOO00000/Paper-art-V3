# Heavily Crumpled Paper

Five procedurally generated sheets (960×720, seeds 23/41/67/89/103): graph paper
that was crumpled hard, then smoothed back out — rendered as real 3D heightfield
relief from above. Same recipe, different crumples.

## How it's made (`make_heavy_crumple.py`)

- **Heightfield**: connected crease network (valleys/ridges tapering along each fold),
  large domes/dents (gentle — raised valley floor + high ambient + soft shadows keep
  the big forms light, no dark blotches), plus many **small crumples** around them:
  80 small bumps/dents, 40 short micro-wrinkles, 85 cracks off crease nodes, fine
  mid-scale texture and broad cockling.
- **Rendering**: per-pixel normals → lambert (light upper-left), concavity AO,
  crease-core darkening, horizon cast shadows marched toward the light.
- **Graph paper**: 24px minor / 120px major grid + margin frame, sampled in flat-sheet
  coordinates through a warp field (noise drift + height-gradient stretch + pull toward
  the nearest crease) — lines stretch over domes and bunch at folds. Lines live in the
  albedo (2× supersampled mask), so they shade with the relief.

## Outputs (`assets/`)

- `heavy_01_graph.png` … `heavy_05_graph.png` — graph versions
- `heavy_01.png` … `heavy_05.png` — plain versions (same sheets, no grid)
- `contact_5.png` — contact sheet of the five graph versions

## Regenerate

```bash
python3 make_heavy_crumple.py   # ≈20 s, deterministic (seeds 23/41/67/89/103)
```

Gallery: `index.html` in this folder (served on port 8003).

## History

Earlier iterations (flat-shaded sheets, a 4-sheet 3D set, pixel-art snails, mushroom)
were deleted at the user's request on 2026-12-31 — only these heavily crumpled
sheets remain. Key fixes along the way: creases widened from ink-like σ1.35 cracks to soft
σ3 folds; big dark blotches removed via gentler bumps, raised clip floor, higher
ambient and softer horizon shadows; small-crumple density added last.

## Second engine — iterative crumple/flatten (`make_flat_crumple.py`)

Kept alongside the heavy engine above. Process, **3 cycles**: (1) apply a fresh
crumple-noise layer (crease network, domes/dents, wrinkles, cracks, micro texture —
each cycle a new random draw, slightly gentler and sparser); (2) **reduce the power**
of the accumulated noise — gaussian blur (σ≈1.4) + scale heights by ~0.46 — so the
sheet gets less hilly and more flat; repeat. The result is a mostly flat sheet carrying
layered ghost creases from all three crumples. Same renderer (normals/AO/soft horizon
shadows) and smooth warped graph lines.

Outputs in `assets/`: `flat_01..05_graph.png`, `flat_01..05.png`, `contact_flat5.png`
(seeds 23/41/67/89/103, same set as the heavy sheets for comparison).
Regenerate: `python3 make_flat_crumple.py` (≈22 s).

## Pencil-line generator (`linegen.py`)

Input a path, output a graphite-pencil stroke following it (style matched to a
reference swoosh: tapered width, rough feathered edges, speckled anisotropic grain,
uneven density along the stroke, soft halo + stray graphite specks). Transparent
RGBA PNG, so it composites onto the paper sheets above.

Inputs: a point list (Catmull-Rom smoothed, `--tension` 0 = sharp corners) or an
SVG-style path string (`M/L/C/Q/Z`, absolute or relative).

```bash
python3 linegen.py --path "M 30 320 C 220 120, 420 60, 560 150 L 470 260 C 640 300, 850 180, 1080 220" \
    --size 1600x400 --out line.png --seed 5
python3 linegen.py --points "10,200 200,80 400,220 700,120" --bg assets/flat_01.png --out on_paper.png
python3 linegen.py --demo   # swoosh vs reference, path tests, on-paper demo
```

Knobs: `--width` (px, default ~1.65% of canvas width), `--grain`, `--rough`,
`--dark`, `--seed`. How it works: the path is resampled by arc length; every canvas
pixel finds its nearest path sample (KDTree) giving arc position `s` and signed
normal distance `d`; width envelope + edge wander come from 1-D noise over `s`;
grain is 2-D noise in `(s, d)` space stretched along the stroke (dragged-pencil
streaks); halo/fuzz are blurs of the core. Outputs in `assets_lines/`
(`compare.png`, `tests.png`, `on_paper.png`, `swoosh.png`, `cli_example.png`).
Note: stroke ends are true tapered caps now (the along-track overshoot past a path
endpoint is folded into the distance field instead of shooting a thin needle past
the end); the demo images were regenerated with the fix.

## Crumpled-paper snail (`make_crumpled_snail.py`)

Both generators combined: a snail whose **shape is crumpled paper** and whose details
are **pencil lines**. The silhouette (long flat foot, pointed tail, raised head with
gentle chin/throat, ringed eye stalks, tilted shell dome — `BODY_FRAC` / `SHELL` /
`STALKS`) and the line paths (body outline split where the back dives under the shell,
shell rim + true whorl spiral around an offset centre, body fold + foot fringe + mouth
lines, stalk edge lines, eye rings/dots) are fixed, hand-chosen templates; everything
textured is procedural per seed. Fill is the **latest flat-engine graph paper**
(crumple → flatten ×3, printed grid warped by the relief, margin frame cropped out,
grid running continuously across shell and body; slightly softened grid so the pencil
lines dominate) — `--engine heavy` for the heavy-engine graph fill, `--no-graph` for
the original plain texture.

```bash
python3 make_crumpled_snail.py                       # seeds 101/202/303 -> snail2_01..03
python3 make_crumpled_snail.py --seeds 7 8           # any paper seeds (line seed derives)
python3 make_crumpled_snail.py --engine heavy --seeds 23
python3 make_crumpled_snail.py --no-graph --seeds 101
```

Outputs in `assets_snail/` (1440×1080): v2 `snail2_01.png`, `snail2_02.png`,
`snail2_03.png`, `snail2_heavy23.png`, `contact_snail2.png`; v1 (plain, 1280×960)
`snail_01..03.png`, `snail_heavy23.png`, `contact_snail.png` kept for comparison.
To design a different creature, edit the shape/line template constants at the top of
the script — the seed machinery stays.

Interactive version: `../snail-studio/` ("Snail Studio", `python3 server.py`, port
8004) — draw/drag your own cut-out shape over fresh seeded graph paper, sketch paths
and get them back as `linegen` strokes, paint a transparent colour mask over parts of
the paper, re-roll seeds, export PNG. See `../snail-studio/README.md`.
