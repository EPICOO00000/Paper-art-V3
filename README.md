# Paper-art-V3

## Snail Studio

A static, dependency-free website for GitHub Pages. Paper textures, pencil
strokes, and the snail preset are generated locally in the browser.

### Files

```text
index.html      Website entry point
js/engine.js    Browser-based artwork generators
.nojekyll       Static asset configuration
LICENSE         MIT license
```

### Publish with GitHub Pages

1. Merge changes into `main`.
2. Open **Settings → Pages → Build and deployment**.
3. Choose **Deploy from a branch**.
4. Select the `main` branch and the `/ (root)` folder, then save.

There is no build step and no Python dependency for the hosted website.
For a local preview, serve this directory with any static file server.

### Tools

- **Shape cut-out** — draw points / drag points; the crumpled graph paper is
  clipped inside the shape. No outline is drawn for you.
- **Pen brush** — a separate freehand brush for writing/drawing anywhere.
  Width reacts to speed (and stylus pressure), ends taper, grain is seeded.
  The pen never follows the shape outline automatically. "Add snail guide
  lines" inserts the template snail drawing as ordinary pen strokes.
  Finished strokes and guide lines are rendered with the latest pastel/
  crayon line generator (continuous grain body with no blank holes,
  direction-aware width, pastel melt and powder-tooth post-pass), ported
  into `js/engine.js` from the final Python `linegen.py`.
- **Colour brush** — paints a transparent colour mask clipped to the shape
  as one continuous stroke. Painting over the same spot again *replaces*
  the colour at the chosen opacity instead of stacking it darker.
- **Paper/pen seeds** — 🎲 re-rolls the crumple and the pencil grain
  independently; export downloads a 1440×1080 PNG with a transparent
  background outside the cut-out.
