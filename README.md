# Paper-art-V3

## Snail Studio — static GitHub Pages edition

The website entry point is **`index.html`** at the repository root. It is a
self-contained static app: paper textures, pencil strokes, and the snail preset
are generated in the browser by `js/engine.js`. Python is **not** required to
view or use the GitHub Pages site.

### Publish with GitHub Pages

1. Merge changes into `main`.
2. In GitHub, open **Settings → Pages → Build and deployment**.
3. Choose **Deploy from a branch** as the source.
4. Select the `main` branch and the `/ (root)` folder, then save.

The root `index.html`, `js/`, and `.nojekyll` files are already arranged for
branch-based Pages deployment; no build step is required.

For a local static preview, run any static file server from the repository root,
for example:

```bash
python3 -m http.server 8000
```

Then open the local server URL in a browser. No build step or package install is
needed.

### Repository layout

```text
index.html                 Static editor / GitHub Pages entry point
js/engine.js               Browser paper, pencil, and snail generators
.nojekyll                  Keep static asset paths unchanged
snail-studio-repo/         Original Python implementation and reference assets
```

The original Python version in `snail-studio-repo/` remains available for local
experimentation and regeneration. It uses NumPy, SciPy, and Pillow, but those
dependencies are not part of the static Pages deployment.
