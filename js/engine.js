/*
 * Snail Studio browser engine
 *
 * This is a dependency-free, static-site edition of the procedural artwork.
 * It intentionally uses small offscreen canvases: the editor composites them
 * at 1440x1080, while generation happens at 720x540 to keep Pages fast.
 */
(function () {
  "use strict";

  const FULL_W = 1440;
  const FULL_H = 1080;
  const WORK_W = 720;
  const WORK_H = 540;
  const SCALE = WORK_W / FULL_W;
  const PAPER_SCALE = WORK_W / 960;
  const TAU = Math.PI * 2;
  const GRAPHITE = [94, 94, 100];

  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const lerp = (a, b, t) => a + (b - a) * t;
  const yieldFrame = () => new Promise(resolve => setTimeout(resolve, 0));

  function makeCanvas(w, h) {
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    return c;
  }

  /* ---------------------------------------------------------- randomness -- */
  function rngFor(seed) {
    let a = (Number(seed) || 1) >>> 0;
    return function () {
      a |= 0;
      a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function normal(rng) {
    let u = 0;
    let v = 0;
    while (u === 0) u = rng();
    while (v === 0) v = rng();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(TAU * v);
  }

  function noiseArray(rng, n, spacing) {
    const count = Math.ceil(n / spacing) + 3;
    const knots = new Float32Array(count);
    for (let i = 0; i < count; i++) knots[i] = normal(rng);
    const out = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const x = i / spacing;
      const k = Math.floor(x);
      const f = x - k;
      const s = f * f * (3 - 2 * f);
      out[i] = lerp(knots[k], knots[k + 1], s);
    }
    return out;
  }

  /* ------------------------------------------------------- field helpers -- */
  function valueNoiseField(rng, w, h, scale) {
    scale = Math.max(1, scale);
    const gw = Math.ceil(w / scale) + 2;
    const gh = Math.ceil(h / scale) + 2;
    const grid = new Float32Array(gw * gh);
    for (let i = 0; i < grid.length; i++) grid[i] = normal(rng);
    const out = new Float32Array(w * h);
    for (let y = 0; y < h; y++) {
      const gy = y / scale;
      const y0 = Math.floor(gy);
      const fy = gy - y0;
      const sy = fy * fy * (3 - 2 * fy);
      for (let x = 0; x < w; x++) {
        const gx = x / scale;
        const x0 = Math.floor(gx);
        const fx = gx - x0;
        const sx = fx * fx * (3 - 2 * fx);
        const i = y0 * gw + x0;
        const a = grid[i];
        const b = grid[i + 1];
        const c = grid[i + gw];
        const d = grid[i + gw + 1];
        const top = lerp(a, b, sx);
        const bottom = lerp(c, d, sx);
        out[y * w + x] = lerp(top, bottom, sy);
      }
    }
    return out;
  }

  function addField(target, field, amount) {
    for (let i = 0; i < target.length; i++) target[i] += field[i] * amount;
  }

  function boxBlur(src, w, h, radius) {
    radius = Math.max(0, Math.round(radius));
    if (radius === 0) return src.slice();
    const tmp = new Float32Array(src.length);
    const out = new Float32Array(src.length);
    const diameter = radius * 2 + 1;
    const at = (x, y) => src[clamp(y, 0, h - 1) * w + clamp(x, 0, w - 1)];

    for (let y = 0; y < h; y++) {
      let sum = 0;
      for (let k = -radius; k <= radius; k++) sum += at(k, y);
      for (let x = 0; x < w; x++) {
        tmp[y * w + x] = sum / diameter;
        sum += at(x + radius + 1, y) - at(x - radius, y);
      }
    }
    for (let x = 0; x < w; x++) {
      let sum = 0;
      for (let k = -radius; k <= radius; k++) sum += tmp[clamp(k, 0, h - 1) * w + x];
      for (let y = 0; y < h; y++) {
        out[y * w + x] = sum / diameter;
        sum += tmp[clamp(y + radius + 1, 0, h - 1) * w + x] -
               tmp[clamp(y - radius, 0, h - 1) * w + x];
      }
    }
    return out;
  }

  function blurField(src, w, h, radius) {
    if (radius <= 0) return src.slice();
    const passes = radius > 2 ? 2 : 1;
    let out = src;
    for (let i = 0; i < passes; i++) {
      out = boxBlur(out, w, h, Math.max(1, Math.round(radius / passes)));
    }
    return out;
  }

  function sampleMedian(values) {
    const sample = [];
    for (let i = 0; i < values.length; i += 17) sample.push(values[i]);
    sample.sort((a, b) => a - b);
    return sample.length ? sample[Math.floor(sample.length / 2)] : 1;
  }

  /* --------------------------------------------------------- paper height -- */
  function addBump(field, w, h, cx, cy, angle, sx, sy, amp) {
    if (Math.abs(amp) < 0.0001) return;
    sx = Math.max(1, sx);
    sy = Math.max(1, sy);
    const reach = Math.max(sx, sy) * 3;
    const x0 = Math.max(0, Math.floor(cx - reach));
    const x1 = Math.min(w - 1, Math.ceil(cx + reach));
    const y0 = Math.max(0, Math.floor(cy - reach));
    const y1 = Math.min(h - 1, Math.ceil(cy + reach));
    const ca = Math.cos(angle);
    const sa = Math.sin(angle);
    for (let y = y0; y <= y1; y++) {
      const dy = y - cy;
      for (let x = x0; x <= x1; x++) {
        const dx = x - cx;
        const xr = dx * ca + dy * sa;
        const yr = -dx * sa + dy * ca;
        const q = (xr / sx) ** 2 + (yr / sy) ** 2;
        if (q < 14) field[y * w + x] += amp * Math.exp(-0.5 * q);
      }
    }
  }

  function addBumps(rng, field, w, h, count, minSize, maxSize, amp) {
    for (let i = 0; i < count; i++) {
      const sx = lerp(minSize, maxSize, rng()) * PAPER_SCALE;
      addBump(
        field, w, h,
        rng() * w, rng() * h, rng() * Math.PI,
        sx, sx * lerp(0.4, 1, rng()), normal(rng) * amp
      );
    }
  }

  function applySegment(field, w, h, ax, ay, bx, by, amp, sigma, rng) {
    sigma = Math.max(0.7, sigma);
    const pad = 4.5 * sigma + 3;
    const x0 = Math.max(0, Math.floor(Math.min(ax, bx) - pad));
    const x1 = Math.min(w - 1, Math.ceil(Math.max(ax, bx) + pad));
    const y0 = Math.max(0, Math.floor(Math.min(ay, by) - pad));
    const y1 = Math.min(h - 1, Math.ceil(Math.max(ay, by) + pad));
    if (x1 < x0 || y1 < y0) return;
    const vx = bx - ax;
    const vy = by - ay;
    const l2 = vx * vx + vy * vy || 1;
    const phase = rng() * TAU;
    const frequency = lerp(1, 2.6, rng());
    const denom = 2 * sigma * sigma;
    for (let y = y0; y <= y1; y++) {
      for (let x = x0; x <= x1; x++) {
        const t = clamp(((x - ax) * vx + (y - ay) * vy) / l2, 0, 1);
        const px = ax + t * vx;
        const py = ay + t * vy;
        const d2 = (x - px) ** 2 + (y - py) ** 2;
        if (d2 > pad * pad) continue;
        const taper = 0.25 + 0.75 * Math.pow(Math.max(0, Math.sin(Math.PI * t)), 0.55);
        const wobble = 0.90 + 0.10 * Math.sin(t * Math.PI * frequency + phase);
        field[y * w + x] += amp * taper * wobble * Math.exp(-d2 / denom);
      }
    }
  }

  function addNetwork(rng, field, w, h, spacing, depth) {
    spacing = Math.max(24, spacing * PAPER_SCALE);
    const nx = Math.ceil(w / spacing) + 1;
    const ny = Math.ceil(h / spacing) + 1;
    const nodes = [];
    for (let gy = 0; gy < ny; gy++) {
      for (let gx = 0; gx < nx; gx++) {
        nodes.push({
          x: clamp((gx + 0.5) * spacing + normal(rng) * spacing * 0.20, 4, w - 5),
          y: clamp((gy + 0.5) * spacing + normal(rng) * spacing * 0.20, 4, h - 5)
        });
      }
    }
    const edges = [];
    const at = (x, y) => y * nx + x;
    for (let y = 0; y < ny; y++) {
      for (let x = 0; x < nx; x++) {
        if (x + 1 < nx && rng() < 0.82) edges.push([at(x, y), at(x + 1, y)]);
        if (y + 1 < ny && rng() < 0.82) edges.push([at(x, y), at(x, y + 1)]);
        if (x + 1 < nx && y + 1 < ny && rng() < 0.10) edges.push([at(x, y), at(x + 1, y + 1)]);
      }
    }
    for (const [ia, ib] of edges) {
      const a = nodes[ia];
      const b = nodes[ib];
      const vx = b.x - a.x;
      const vy = b.y - a.y;
      const len = Math.hypot(vx, vy) || 1;
      const off = normal(rng) * spacing * 0.035;
      const mx = clamp((a.x + b.x) / 2 - vy / len * off, 2, w - 3);
      const my = clamp((a.y + b.y) / 2 + vx / len * off, 2, h - 3);
      const ridge = rng() < 0.22;
      const amp = depth * lerp(0.55, 1.25, rng()) * (ridge ? 0.55 : -1);
      const sigma = lerp(3.0, 4.6, rng()) * PAPER_SCALE;
      applySegment(field, w, h, a.x, a.y, mx, my, amp, sigma, rng);
      applySegment(field, w, h, mx, my, b.x, b.y, amp, sigma, rng);
    }
    return nodes;
  }

  function addRandomCreases(rng, field, w, h, count, minLen, maxLen, ampMin, ampMax, sigmaMin, sigmaMax, nodes) {
    for (let i = 0; i < count; i++) {
      let ax;
      let ay;
      if (nodes && nodes.length && rng() < 0.65) {
        const n = nodes[Math.floor(rng() * nodes.length)];
        ax = n.x;
        ay = n.y;
      } else {
        ax = rng() * w;
        ay = rng() * h;
      }
      const angle = rng() * TAU;
      const len = lerp(minLen, maxLen, rng()) * PAPER_SCALE;
      const bx = clamp(ax + Math.cos(angle) * len, 2, w - 3);
      const by = clamp(ay + Math.sin(angle) * len, 2, h - 3);
      const amp = normal(rng) * lerp(ampMin, ampMax, rng());
      applySegment(field, w, h, ax, ay, bx, by, amp, lerp(sigmaMin, sigmaMax, rng()) * PAPER_SCALE, rng);
    }
  }

  function lineDistance(coord, spacing) {
    return Math.abs(coord / spacing - Math.round(coord / spacing)) * spacing;
  }

  async function createPaper(seed, engineName, graph) {
    const engine = engineName === "heavy" ? "heavy" : "flat";
    const rng = rngFor(Number(seed) || 101);
    const w = WORK_W;
    const h = WORK_H;

    // Let the status message paint before the first field is built.
    await yieldFrame();
    let field = new Float32Array(w * h);
    const heavy = engine === "heavy";
    if (heavy) {
      addField(field, valueNoiseField(rng, w, h, 95 * PAPER_SCALE), 1.5);
      addField(field, valueNoiseField(rng, w, h, 36 * PAPER_SCALE), 0.45);
      addBumps(rng, field, w, h, 24, 90, 320, 3.5);
      addBumps(rng, field, w, h, 60, 20, 70, 1.0);
      addField(field, valueNoiseField(rng, w, h, 15 * PAPER_SCALE), 0.4);
      const nodes = addNetwork(rng, field, w, h, 128, 1.8);
      addRandomCreases(rng, field, w, h, 24, 130, 430, 1.0, 2.8, 5, 12, null);
      addRandomCreases(rng, field, w, h, 65, 30, 95, 0.35, 0.75, 3.2, 4.2, nodes);
      addRandomCreases(rng, field, w, h, 30, 35, 120, 0.5, 1.2, 3.0, 4.0, null);
      field = blurField(field, w, h, 1);
      // Normalize the relief before clipping. Overlapping broad bumps can
      // otherwise create large flat plateaus at the clip boundaries.
      let mean = 0;
      for (let i = 0; i < field.length; i++) mean += field[i];
      mean /= field.length;
      let variance = 0;
      for (let i = 0; i < field.length; i++) variance += (field[i] - mean) ** 2;
      const deviation = Math.sqrt(variance / field.length) || 1;
      for (let i = 0; i < field.length; i++) {
        field[i] = clamp((field[i] - mean) / deviation * 2.2, -7, 7);
      }
    } else {
      const cycles = [
        { net: 240, depth: 3.4, bumps: 26, small: 32, ridges: 12, cracks: 30, micro: 14, keep: 0.48, blur: 1.4 },
        { net: 220, depth: 2.8, bumps: 22, small: 40, ridges: 10, cracks: 36, micro: 18, keep: 0.46, blur: 1.4 },
        { net: 260, depth: 2.3, bumps: 18, small: 48, ridges: 9, cracks: 42, micro: 22, keep: 0.44, blur: 1.3 }
      ];
      for (const cycle of cycles) {
        addField(field, valueNoiseField(rng, w, h, 95 * PAPER_SCALE), 0.8);
        addField(field, valueNoiseField(rng, w, h, 15 * PAPER_SCALE), 0.30);
        addBumps(rng, field, w, h, cycle.bumps, 90, 320, 6.5);
        addBumps(rng, field, w, h, cycle.small, 20, 70, 1.7);
        const nodes = addNetwork(rng, field, w, h, cycle.net, cycle.depth);
        addRandomCreases(rng, field, w, h, cycle.ridges, 130, 430, 1.6, 4.2, 6, 16, null);
        addRandomCreases(rng, field, w, h, cycle.cracks, 30, 95, cycle.depth * 0.35, cycle.depth * 0.6, 3.2, 3.2, nodes);
        addRandomCreases(rng, field, w, h, cycle.micro, 35, 120, 0.9, 2.0, 3.0, 4.5, null);
        field = blurField(field, w, h, cycle.blur * PAPER_SCALE);
        for (let i = 0; i < field.length; i++) field[i] *= cycle.keep;
        await yieldFrame();
      }
      field = blurField(field, w, h, 1);
      for (let i = 0; i < field.length; i++) field[i] = clamp(field[i], -10, 8);
    }

    await yieldFrame();
    const blurred = blurField(field, w, h, 7);
    const warpX = valueNoiseField(rng, w, h, 150 * PAPER_SCALE);
    const warpY = valueNoiseField(rng, w, h, 150 * PAPER_SCALE);
    const dx = new Float32Array(w * h);
    const dy = new Float32Array(w * h);
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = y * w + x;
        const left = blurred[y * w + Math.max(0, x - 1)];
        const right = blurred[y * w + Math.min(w - 1, x + 1)];
        const up = blurred[Math.max(0, y - 1) * w + x];
        const down = blurred[Math.min(h - 1, y + 1) * w + x];
        const gx = (right - left) / 2;
        const gy = (down - up) / 2;
        dx[i] = 4.5 * PAPER_SCALE * warpX[i] - (heavy ? 0.45 : 0.35) * gx * 14;
        dy[i] = 4.5 * PAPER_SCALE * warpY[i] - (heavy ? 0.45 : 0.35) * gy * 14;
      }
    }

    const exagg = heavy ? 1.65 : 1.75;
    const ambient = heavy ? 0.44 : 0.46;
    const elevated = new Float32Array(field.length);
    for (let i = 0; i < field.length; i++) elevated[i] = field[i] * exagg;
    const concave = blurField(field, w, h, 9);
    const light = new Float32Array(field.length);
    const lx = -Math.SQRT1_2;
    const ly = -Math.SQRT1_2;
    const elev = 50 * Math.PI / 180;
    const Lx = Math.cos(elev) * lx;
    const Ly = Math.cos(elev) * ly;
    const Lz = Math.sin(elev);
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = y * w + x;
        const gx = (elevated[y * w + Math.min(w - 1, x + 1)] - elevated[y * w + Math.max(0, x - 1)]) / 2;
        const gy = (elevated[Math.min(h - 1, y + 1) * w + x] - elevated[Math.max(0, y - 1) * w + x]) / 2;
        const inv = 1 / Math.sqrt(gx * gx + gy * gy + 1);
        const diffuse = Math.max(0, (-gx * Lx - gy * Ly + Lz) * inv);
        let value = ambient + (1 - ambient) * diffuse;
        const occ = clamp((concave[i] - field[i]) / 2, 0, 1);
        value *= 1 - (heavy ? 0.40 : 0.38) * occ;
        light[i] = value;
      }
    }
    const median = sampleMedian(light) || 1;
    for (let i = 0; i < light.length; i++) light[i] = clamp(light[i] / median * 0.97, 0.13, 1.12);

    const fibreA = valueNoiseField(rng, w, h, 3 * PAPER_SCALE);
    const fibreB = valueNoiseField(rng, w, h, 9 * PAPER_SCALE);
    const image = new ImageData(w, h);
    const data = image.data;
    const minor = 24 * PAPER_SCALE;
    const major = 120 * PAPER_SCALE;
    const graphColor = [112, 138, 172];
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = y * w + x;
        const p = i * 4;
        const fibre = 1 + 0.016 * fibreA[i] + 0.010 * fibreB[i];
        let r = 240 * fibre;
        let g = 234 * fibre;
        let b = 220 * fibre;
        if (graph) {
          const u = x - dx[i];
          const v = y - dy[i];
          const dmin = Math.min(lineDistance(u, minor), lineDistance(v, minor));
          const dmaj = Math.min(lineDistance(u, major), lineDistance(v, major));
          const mMinor = Math.exp(-((dmin / (1.5 * PAPER_SCALE)) ** 2));
          const mMajor = Math.exp(-((dmaj / (1.9 * PAPER_SCALE)) ** 2));
          const f = clamp(0.34 * mMinor + 0.58 * mMajor, 0, 1) * 0.82;
          r = r * (1 - f) + graphColor[0] * f;
          g = g * (1 - f) + graphColor[1] * f;
          b = b * (1 - f) + graphColor[2] * f;
        }
        const l = light[i];
        data[p] = clamp(r * l, 0, 255);
        data[p + 1] = clamp(g * l, 0, 255);
        data[p + 2] = clamp(b * l, 0, 255);
        data[p + 3] = 255;
      }
    }
    const out = makeCanvas(w, h);
    out.getContext("2d").putImageData(image, 0, 0);
    return out;
  }

  /* --------------------------------------------------------- pencil lines -- */
  function smoothPath(points, closed, perSeg) {
    if (!points || points.length < 2) return (points || []).slice();
    const pts = points.map(p => [Number(p[0]), Number(p[1])]);
    const isClosed = closed || (pts.length > 3 && Math.hypot(pts[0][0] - pts[pts.length - 1][0], pts[0][1] - pts[pts.length - 1][1]) < 0.5);
    if (isClosed && pts.length > 3) {
      if (Math.hypot(pts[0][0] - pts[pts.length - 1][0], pts[0][1] - pts[pts.length - 1][1]) < 0.5) pts.pop();
      const n = pts.length;
      const out = [];
      for (let i = 0; i < n; i++) {
        const p0 = pts[(i - 1 + n) % n];
        const p1 = pts[i];
        const p2 = pts[(i + 1) % n];
        const p3 = pts[(i + 2) % n];
        for (let j = 0; j < perSeg; j++) {
          const t = j / perSeg;
          const t2 = t * t;
          const t3 = t2 * t;
          out.push([
            0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
            0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
          ]);
        }
      }
      out.push(out[0].slice());
      return out;
    }
    if (pts.length < 3) return pts;
    const out = [];
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[Math.max(0, i - 1)];
      const p1 = pts[i];
      const p2 = pts[i + 1];
      const p3 = pts[Math.min(pts.length - 1, i + 2)];
      for (let j = 0; j < perSeg; j++) {
        const t = j / perSeg;
        const t2 = t * t;
        const t3 = t2 * t;
        out.push([
          0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
          0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
        ]);
      }
    }
    out.push(pts[pts.length - 1].slice());
    return out;
  }

  function tracePolyline(ctx, pts) {
    if (!pts.length) return;
    ctx.beginPath();
    ctx.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
    ctx.stroke();
  }

  /* ------------------------------------------------------ pastel lines --
   * Latest pastel/crayon stroke renderer: a faithful browser port of the
   * final Python linegen.py render_stroke (the approved version).
   * Arc-length resampling, direction-aware width (thin when travelling
   * vertically, wide when travelling horizontally), saturated sine taper
   * envelope, endpoint caps folded into the core distance, anisotropic
   * graphite grain in (arc, normal) space with a continuous core floor
   * (no blank holes), layered halo/fuzz/specks, pastel melt blur, then
   * the elongated powder-tooth post-pass. Lengths are in the caller's
   * working units; `u` scales the full-resolution (1440px) constants.
   */
  function makeGrainField(rng, sScale, dScale, shapeS, shapeD) {
    const g = new Float32Array(shapeS * shapeD);
    for (let i = 0; i < g.length; i++) g[i] = normal(rng);
    const wrap = (v, m) => ((v % m) + m) % m;
    return function (s, d) {
      const x = s / sScale, y = d / dScale;
      const x0 = Math.floor(x), y0 = Math.floor(y);
      const fx = x - x0, fy = y - y0;
      const xa = wrap(x0, shapeS), xb = wrap(x0 + 1, shapeS);
      const ya = wrap(y0, shapeD), yb = wrap(y0 + 1, shapeD);
      const top = lerp(g[ya * shapeS + xa], g[ya * shapeS + xb], fx);
      const bot = lerp(g[yb * shapeS + xa], g[yb * shapeS + xb], fx);
      return clamp(0.5 + lerp(top, bot, fy) * 0.55, 0, 1);
    };
  }

  function noise1dSamples(rng, sArr, scale) {
    // Python noise1d: Gaussian knots every `scale` px of arc, linear interp.
    const total = sArr.length ? sArr[sArr.length - 1] : 0;
    const n = Math.floor(total / scale) + 3;
    const knots = new Float32Array(n);
    for (let i = 0; i < n; i++) knots[i] = normal(rng);
    const out = new Float32Array(sArr.length);
    let k = 0;
    for (let i = 0; i < sArr.length; i++) {
      while (k < n - 2 && sArr[i] > (k + 1) * scale) k++;
      const t = clamp((sArr[i] - k * scale) / scale, 0, 1);
      out[i] = lerp(knots[k], knots[k + 1], t);
    }
    return out;
  }

  function gaussBlurField(src, w, h, sigma) {
    if (sigma < 0.15) return src.slice();
    if (sigma < 1.5) {
      // small exact kernel (pastel melt / final settle passes)
      const radius = Math.max(1, Math.ceil(sigma * 2.5));
      const kernel = new Float32Array(radius * 2 + 1);
      let sum = 0;
      for (let i = -radius; i <= radius; i++) {
        kernel[i + radius] = Math.exp(-(i * i) / (2 * sigma * sigma));
        sum += kernel[i + radius];
      }
      for (let i = 0; i < kernel.length; i++) kernel[i] /= sum;
      const tmp = new Float32Array(src.length);
      const out = new Float32Array(src.length);
      for (let y = 0; y < h; y++) {
        const row = y * w;
        for (let x = 0; x < w; x++) {
          let acc = 0;
          for (let kk = -radius; kk <= radius; kk++) {
            let xx = x + kk; xx = xx < 0 ? 0 : (xx >= w ? w - 1 : xx);
            acc += kernel[kk + radius] * src[row + xx];
          }
          tmp[row + x] = acc;
        }
      }
      for (let y = 0; y < h; y++) {
        for (let x = 0; x < w; x++) {
          let acc = 0;
          for (let kk = -radius; kk <= radius; kk++) {
            let yy = y + kk; yy = yy < 0 ? 0 : (yy >= h ? h - 1 : yy);
            acc += kernel[kk + radius] * tmp[yy * w + x];
          }
          out[y * w + x] = acc;
        }
      }
      return out;
    }
    // larger sigmas (halo/fuzz): three box passes approximate a Gaussian
    // well at a fraction of the cost (the paper engine does the same).
    const radius = Math.max(1, Math.round(sigma - 0.5));
    let cur = src;
    for (let p = 0; p < 3; p++) cur = boxBlur(cur, w, h, radius);
    return cur;
  }

  function buildKdTree(pts) {
    function build(ids, depth) {
      if (!ids.length) return null;
      const axis = depth % 2;
      ids.sort((a, b) => pts[a][axis] - pts[b][axis]);
      const mid = ids.length >> 1;
      return {
        i: ids[mid], axis,
        left: build(ids.slice(0, mid), depth + 1),
        right: build(ids.slice(mid + 1), depth + 1)
      };
    }
    return build(pts.map((_, i) => i), 0);
  }

  function kdNearest(root, pts, x, y) {
    let best = -1, bestD2 = Infinity;
    function search(node) {
      if (!node) return;
      const p = pts[node.i];
      const dx = x - p[0], dy = y - p[1];
      const d2 = dx * dx + dy * dy;
      if (d2 < bestD2) { bestD2 = d2; best = node.i; }
      const diff = node.axis === 0 ? dx : dy;
      const near = diff <= 0 ? node.left : node.right;
      const far = diff <= 0 ? node.right : node.left;
      search(near);
      if (diff * diff < bestD2) search(far);
    }
    search(root);
    return best;
  }

  function smoothVariablePath(pts3) {
    // Same gentle smoothing as the Python studio's smooth_freehand:
    // two [1,2,1]/4 moving-average passes on dense paths, then Catmull-Rom.
    let pts = pts3.map(p => [p[0], p[1], p[2]]);
    if (pts.length > 24) {
      for (let pass = 0; pass < 2; pass++) {
        const sm = pts.map(p => p.slice());
        for (let i = 1; i < pts.length - 1; i++) {
          for (let c = 0; c < 3; c++)
            sm[i][c] = (pts[i - 1][c] + 2 * pts[i][c] + pts[i + 1][c]) / 4;
        }
        pts = sm;
      }
    }
    if (pts.length < 3) return pts;
    const perSeg = pts.length > 40 ? 10 : 48;
    const ext = [pts[0]].concat(pts, [pts[pts.length - 1]]);
    const out = [];
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = ext[i], p1 = ext[i + 1], p2 = ext[i + 2], p3 = ext[i + 3];
      for (let j = 0; j < perSeg; j++) {
        const t = j / perSeg, t2 = t * t, t3 = t2 * t;
        const pt = [];
        for (let c = 0; c < 3; c++) {
          pt.push(0.5 * (2 * p1[c] + (-p0[c] + p2[c]) * t +
                         (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * t2 +
                         (-p0[c] + 3 * p1[c] - 3 * p2[c] + p3[c]) * t3));
        }
        out.push(pt);
      }
    }
    out.push(pts[pts.length - 1].slice());
    return out;
  }

  function resampleVariable(pts3, step) {
    const cum = [0];
    for (let i = 1; i < pts3.length; i++)
      cum.push(cum[i - 1] + Math.hypot(pts3[i][0] - pts3[i - 1][0], pts3[i][1] - pts3[i - 1][1]));
    const total = cum[cum.length - 1];
    if (total < 1e-6 || step <= 0) return { pts: pts3, s: cum, total: Math.max(total, 0) };
    const sArr = [0];
    for (let s = step; s < total; s += step) sArr.push(s);
    sArr.push(total);
    const pts = [];
    let seg = 1;
    for (const s of sArr) {
      while (seg < cum.length - 1 && cum[seg] < s) seg++;
      const span = (cum[seg] - cum[seg - 1]) || 1;
      const f = clamp((s - cum[seg - 1]) / span, 0, 1);
      const a = pts3[seg - 1], b = pts3[seg];
      pts.push([lerp(a[0], b[0], f), lerp(a[1], b[1], f), lerp(a[2], b[2], f)]);
    }
    return { pts, s: sArr, total };
  }

  function renderStrokeLatest(pts3in, canvasW, canvasH, u, seed, dark, envMode) {
    const empty = { canvas: makeCanvas(1, 1), x0: 0, y0: 0 };
    if (!pts3in || pts3in.length < 2) return empty;
    const rng = rngFor((Number(seed) || 1) * 7919);
    const darkness = clamp(Number(dark) || 1, 0.2, 1.5);
    const smooth = smoothVariablePath(pts3in);
    const res = resampleVariable(smooth, 2 * u);
    const P = res.pts, sArc = res.s, total = res.total;
    if (total < 1e-6 || P.length < 2) return empty;
    const n = P.length;
    const txA = new Float32Array(n), tyA = new Float32Array(n);
    const nxA = new Float32Array(n), nyA = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const a = P[Math.max(0, i - 1)], b = P[Math.min(n - 1, i + 1)];
      const dx = b[0] - a[0], dy = b[1] - a[1];
      const len = Math.hypot(dx, dy) || 1;
      txA[i] = dx / len; tyA[i] = dy / len;
      nxA[i] = -tyA[i]; nyA[i] = txA[i];
    }
    const wobN = noise1dSamples(rng, sArc, 120 * u);
    const cenN = noise1dSamples(rng, sArc, 80 * u);
    const widN = noise1dSamples(rng, sArc, 55 * u);
    const denN = noise1dSamples(rng, sArc, 170 * u);
    const halfW = new Float32Array(n), centerOff = new Float32Array(n);
    const densS = new Float32Array(n);
    let maxW = 0;
    const taperLen = Math.min(80 * u, total * 0.18);
    for (let i = 0; i < n; i++) {
      let env;
      if (envMode === "path") {
        const t = clamp(sArc[i] / total, 0, 1);
        env = 0.12 + 0.88 * Math.pow(clamp(Math.sin(Math.PI * t) * 1.9, 0, 1), 0.85);
      } else {
        // freehand: widths already carry speed/pressure; taper the ends
        const dEnd = Math.min(sArc[i], total - sArc[i]);
        const f = taperLen > 0 ? Math.min(1, dEnd / taperLen) : 1;
        env = 0.12 + 0.88 * Math.pow(Math.sin(f * Math.PI / 2), 0.85);
      }
      const dirf = 0.62 + (1.18 - 0.62) * Math.pow(Math.abs(txA[i]), 1.2);
      let hw = 0.5 * P[i][2] * env * clamp(0.80 + 0.42 * wobN[i], 0.5, 1.25);
      hw *= 1 + widN[i] * 0.10;
      hw *= dirf;
      halfW[i] = hw;
      if (P[i][2] > maxW) maxW = P[i][2];
      centerOff[i] = cenN[i] * P[i][2] * 0.08;
      let dens = clamp(0.88 + 0.28 * denN[i], 0.48, 0.88);
      dens *= 0.80 + 0.20 * env;
      densS[i] = dens * darkness;
    }

    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const p of P) {
      if (p[0] < minX) minX = p[0];
      if (p[0] > maxX) maxX = p[0];
      if (p[1] < minY) minY = p[1];
      if (p[1] > maxY) maxY = p[1];
    }
    const margin = Math.floor(maxW * 2.5 + 40 * u);
    const x0 = Math.max(0, Math.floor(minX) - margin);
    const x1 = Math.min(canvasW, Math.ceil(maxX) + margin + 1);
    const y0 = Math.max(0, Math.floor(minY) - margin);
    const y1 = Math.min(canvasH, Math.ceil(maxY) + margin + 1);
    if (x1 <= x0 || y1 <= y0) return empty;
    const bw = x1 - x0, bh = y1 - y0;

    const gs = Math.floor(total / (2 * u)) + 8;
    const g1f = makeGrainField(rng, 3.4 * u, 1.6 * u, gs, 160);
    const g2f = makeGrainField(rng, 1.4 * u, 0.9 * u, gs * 2, 220);
    const skipF = makeGrainField(rng, 55 * u, 5 * u, gs, 64);
    const speckF = makeGrainField(rng, 1.8 * u, 1.1 * u, gs * 2, 160);
    const speck2F = makeGrainField(rng, 2.2 * u, 1.4 * u, gs * 2, 160);
    const toothBigF = makeGrainField(rng, 11 * u, 3 * u, gs, 128);
    const toothFineF = makeGrainField(rng, 4 * u, 1.5 * u, gs, 192);
    const shadeF = makeGrainField(rng, 7 * u, 2.5 * u, gs, 96);

    const tree = buildKdTree(P);
    const count = bw * bh;
    const core = new Float32Array(count), alpha = new Float32Array(count);
    const densPx = new Float32Array(count), shadePx = new Float32Array(count);
    const toothPx = new Float32Array(count), sPx = new Float32Array(count);
    const dPx = new Float32Array(count);
    const edgeSoft = 3.2 * u;
    for (let iy = 0; iy < bh; iy++) {
      const gy = y0 + iy;
      for (let ix = 0; ix < bw; ix++) {
        const gx = x0 + ix;
        const pi = iy * bw + ix;
        const idx = kdNearest(tree, P, gx, gy);
        const s = sArc[idx];
        const dxp = gx - P[idx][0], dyp = gy - P[idx][1];
        const d = dxp * nxA[idx] + dyp * nyA[idx];
        let over = 0;
        if (idx === 0 || idx === n - 1) {
          const proj = dxp * txA[idx] + dyp * tyA[idx];
          over = idx === 0 ? Math.max(-proj, 0) : Math.max(proj, 0);
        }
        const coreDist = Math.sqrt((d - centerOff[idx]) ** 2 + over * over);
        const coreVal = clamp((halfW[idx] - coreDist) / edgeSoft + 0.5, 0, 1);
        core[pi] = coreVal;
        const grain = 0.62 * g1f(s, d) + 0.38 * g2f(s, d);
        const grainAlpha = clamp(1.25 * grain - 0.10, 0, 1);
        const dens = densS[idx];
        densPx[pi] = dens;
        let A = coreVal * grainAlpha * dens;
        const skip = skipF(s, d);
        A *= 0.75 + 0.25 * clamp((skip - 0.18) * 1.8, 0, 1);
        A = Math.max(A, coreVal * 0.40 * dens); // floor: no blank holes
        alpha[pi] = A;
        const toothRaw = 0.55 * toothBigF(s, d) + 0.45 * toothFineF(s, d);
        toothPx[pi] = clamp((toothRaw - 0.5) * 2.5 + 0.5, 0, 1);
        shadePx[pi] = clamp(0.82 + 0.36 * shadeF(s, d), 0.6, 1.2);
        sPx[pi] = s; dPx[pi] = d;
      }
    }

    const halo = gaussBlurField(core, bw, bh, 4 * u);
    for (let pi = 0; pi < count; pi++) {
      const v = halo[pi] * 0.20 * densPx[pi];
      if (v > alpha[pi]) alpha[pi] = v;
    }
    const fuzz = gaussBlurField(core, bw, bh, 7 * u);
    for (let pi = 0; pi < count; pi++) {
      let v = fuzz[pi] * 0.07 * densPx[pi];
      if (v > alpha[pi]) alpha[pi] = v;
      const sp = speckF(sPx[pi], dPx[pi]);
      v = fuzz[pi] * clamp((sp - 0.93) * 9.0, 0, 1) * 0.45 * densPx[pi];
      if (v > alpha[pi]) alpha[pi] = v;
    }
    const fuzzW = gaussBlurField(core, bw, bh, 14 * u);
    for (let pi = 0; pi < count; pi++) {
      const v = fuzzW[pi] * 0.06 * densPx[pi];
      if (v > alpha[pi]) alpha[pi] = v;
    }
    const fuzzXl = gaussBlurField(core, bw, bh, 17 * u);
    for (let pi = 0; pi < count; pi++) {
      const sp2 = speck2F(sPx[pi], dPx[pi]);
      const v = fuzzXl[pi] * clamp((sp2 - 0.88) * 8.0, 0, 1) * 0.50 * densPx[pi];
      if (v > alpha[pi]) alpha[pi] = v;
    }
    // pastel melt: powder settles into the paper
    let A = gaussBlurField(alpha, bw, bh, 0.9 * u);
    // post-pass: uniform powder tooth over the whole stroke, elongated
    // along the stroke direction (big blobs first, then fine ones)
    for (let pi = 0; pi < count; pi++) {
      A[pi] *= 0.52 + 1.15 * toothPx[pi];
      A[pi] += core[pi] * 0.12 * toothPx[pi] * densPx[pi];
    }
    A = gaussBlurField(A, bw, bh, 0.5 * u);

    const img = new ImageData(bw, bh);
    const data = img.data;
    for (let pi = 0; pi < count; pi++) {
      const o = pi * 4;
      const sh = shadePx[pi];
      data[o] = clamp(GRAPHITE[0] * sh, 0, 255);
      data[o + 1] = clamp(GRAPHITE[1] * sh, 0, 255);
      data[o + 2] = clamp(GRAPHITE[2] * sh, 0, 255);
      data[o + 3] = Math.round(clamp(A[pi], 0, 1) * 255);
    }
    const cv = makeCanvas(bw, bh);
    cv.getContext("2d").putImageData(img, 0, 0);
    return { canvas: cv, x0, y0 };
  }

  function renderStroke(sourcePoints, width, seed, dark) {
    // Constant-width template/guide strokes, rendered at work scale.
    const out = makeCanvas(WORK_W, WORK_H);
    if (!sourcePoints || sourcePoints.length < 2) return out;
    const w = Math.max(0.8, Number(width) * SCALE);
    const pts3 = sourcePoints.map(p => [Number(p[0]) * SCALE, Number(p[1]) * SCALE, w]);
    const r = renderStrokeLatest(pts3, WORK_W, WORK_H, SCALE, seed, dark, "path");
    out.getContext("2d").drawImage(r.canvas, r.x0, r.y0);
    return out;
  }

  function renderBrushStroke(ptsWithWidths, seed, dark) {
    // Freehand strokes: [x, y, width] points in full 1440x1080 editor
    // coordinates (width already carries speed/pressure from the pen).
    // Returns {canvas, x0, y0} — a tight bbox canvas to draw at (x0, y0).
    const pts3 = (ptsWithWidths || []).map(p =>
      [Number(p[0]), Number(p[1]), Math.max(0.6, Number(p[2]) || 1)]);
    return renderStrokeLatest(pts3, FULL_W, FULL_H, 1, seed,
                               dark === undefined ? 1 : dark, "ends");
  }

  /* --------------------------------------------------------- snail template -- */
  const BODY_FRAC = [
    [0.062, 0.735], [0.105, 0.665], [0.165, 0.595], [0.275, 0.515],
    [0.430, 0.475], [0.575, 0.470], [0.685, 0.470], [0.760, 0.430],
    [0.795, 0.365], [0.825, 0.285], [0.845, 0.262], [0.888, 0.260],
    [0.905, 0.285], [0.925, 0.380], [0.920, 0.520], [0.908, 0.615],
    [0.922, 0.740], [0.940, 0.820], [0.905, 0.875], [0.650, 0.885],
    [0.380, 0.875], [0.185, 0.850], [0.102, 0.805], [0.072, 0.775]
  ];
  const SHELL = [0.380, 0.452, 0.228, 0.202, -12];
  const STALKS = [
    { base: [0.842, 0.262], ctrl: [0.835, 0.165], tip: [0.855, 0.108], bulb_r: 0.0165 },
    { base: [0.880, 0.258], ctrl: [0.915, 0.150], tip: [0.955, 0.095], bulb_r: 0.0185 }
  ];
  const LINE_PATHS = [
    { name: "body_fold", width: 9, points: [[0.115, 0.708], [0.300, 0.695], [0.500, 0.675], [0.680, 0.642]] },
    { name: "foot_fringe", width: 8, points: [[0.135, 0.815], [0.320, 0.835], [0.540, 0.830], [0.755, 0.842], [0.875, 0.822]] },
    { name: "mouth", width: 6.5, points: [[0.895, 0.555], [0.908, 0.590], [0.900, 0.625]] }
  ];

  const px = fracs => fracs.map(p => [p[0] * FULL_W, p[1] * FULL_H]);

  function closedSpline(points, perSeg) {
    const n = points.length;
    const out = [];
    for (let i = 0; i < n; i++) {
      const p0 = points[(i - 1 + n) % n];
      const p1 = points[i];
      const p2 = points[(i + 1) % n];
      const p3 = points[(i + 2) % n];
      for (let j = 0; j < perSeg; j++) {
        const t = j / perSeg;
        const t2 = t * t;
        const t3 = t2 * t;
        out.push([
          0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
          0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
        ]);
      }
    }
    out.push(out[0].slice());
    return out;
  }

  function ellipsePoints(cx, cy, rx, ry, a0, turns, n, tilt) {
    const out = [];
    const ct = Math.cos(tilt);
    const st = Math.sin(tilt);
    for (let i = 0; i < n; i++) {
      const a = a0 + turns * TAU * i / (n - 1);
      const lx = Math.cos(a) * rx;
      const ly = Math.sin(a) * ry;
      out.push([cx + lx * ct - ly * st, cy + lx * st + ly * ct]);
    }
    return out;
  }

  function shellParams() {
    return [SHELL[0] * FULL_W, SHELL[1] * FULL_H, SHELL[2] * FULL_W, SHELL[3] * FULL_H, SHELL[4] * Math.PI / 180];
  }

  function shellSpiral() {
    const [cx, cy, rx, ry, tilt] = shellParams();
    const ct = Math.cos(tilt);
    const st = Math.sin(tilt);
    const localX = 0.16 * rx;
    const localY = 0.14 * ry;
    const scx = cx + localX * ct - localY * st;
    const scy = cy + localX * st + localY * ct;
    const out = [];
    for (let i = 0; i < 240; i++) {
      const t = i / 239;
      const angle = 0.65 + t * 2.8 * TAU;
      const radius = 0.10 + 0.82 * Math.pow(1 - t, 1.35);
      const lx = Math.cos(angle) * radius * 0.85 * rx;
      const ly = Math.sin(angle) * radius * 0.85 * ry;
      out.push([scx + lx * ct - ly * st, scy + lx * st + ly * ct]);
    }
    return out;
  }

  function quadCurve(a, c, b, n) {
    const out = [];
    for (let i = 0; i < n; i++) {
      const t = i / (n - 1);
      const mt = 1 - t;
      out.push([
        mt * mt * a[0] + 2 * mt * t * c[0] + t * t * b[0],
        mt * mt * a[1] + 2 * mt * t * c[1] + t * t * b[1]
      ]);
    }
    return out;
  }

  function stalkGeometry(st) {
    const base = px([st.base])[0];
    const ctrl = px([st.ctrl])[0];
    const tip = px([st.tip])[0];
    const curve = quadCurve(base, ctrl, tip, 40);
    const left = [];
    const right = [];
    for (let i = 0; i < curve.length; i++) {
      const a = curve[Math.max(0, i - 1)];
      const b = curve[Math.min(curve.length - 1, i + 1)];
      const dx = b[0] - a[0];
      const dy = b[1] - a[1];
      const len = Math.hypot(dx, dy) || 1;
      const nx = -dy / len;
      const ny = dx / len;
      const hw = lerp(0.0135 * FULL_W, 0.0090 * FULL_W, i / (curve.length - 1));
      left.push([curve[i][0] + nx * hw, curve[i][1] + ny * hw]);
      right.push([curve[i][0] - nx * hw, curve[i][1] - ny * hw]);
    }
    const i0 = Math.floor(curve.length * 0.04);
    const i1 = Math.floor(curve.length * 0.96);
    return { curve, left, right, edges: [left.slice(i0, i1), right.slice(i0, i1)], tip };
  }

  function fillPolygon(ctx, points) {
    if (!points.length) return;
    ctx.beginPath();
    ctx.moveTo(points[0][0] * SCALE, points[0][1] * SCALE);
    for (let i = 1; i < points.length; i++) ctx.lineTo(points[i][0] * SCALE, points[i][1] * SCALE);
    ctx.closePath();
    ctx.fill();
  }

  function createSnailMask() {
    const out = makeCanvas(WORK_W, WORK_H);
    const ctx = out.getContext("2d");
    ctx.fillStyle = "#fff";
    fillPolygon(ctx, closedSpline(px(BODY_FRAC), 16));
    const [cx, cy, rx, ry, tilt] = shellParams();
    fillPolygon(ctx, ellipsePoints(cx, cy, rx, ry, 0, 1, 180, tilt));
    for (const st of STALKS) {
      const geometry = stalkGeometry(st);
      fillPolygon(ctx, geometry.left.concat(geometry.right.slice().reverse()));
      ctx.beginPath();
      ctx.arc(geometry.tip[0] * SCALE, geometry.tip[1] * SCALE, st.bulb_r * FULL_W * SCALE, 0, TAU);
      ctx.fill();
    }
    return out;
  }

  function getSnailPaths() {
    const paths = LINE_PATHS.map(line => ({ name: line.name, width: line.width, points: px(line.points) }));
    for (const st of STALKS) {
      const geometry = stalkGeometry(st);
      geometry.edges.forEach((edge, i) => paths.push({ name: `stalk_edge_${i}`, width: 6, dark: 0.9, points: edge }));
    }
    const [cx, cy, rx, ry, tilt] = shellParams();
    paths.push({ name: "shell_rim", width: 13, points: ellipsePoints(cx, cy, rx, ry, 0.55, 1, 200, tilt) });
    paths.push({ name: "shell_spiral", width: 12, points: shellSpiral() });
    for (const st of STALKS) {
      const geometry = stalkGeometry(st);
      const tx = geometry.tip[0];
      const ty = geometry.tip[1];
      const rr = st.bulb_r * FULL_W - 3;
      paths.push({ name: "eye_ring", width: 5.5, dark: 0.85, points: ellipsePoints(tx, ty, rr, rr, -Math.PI / 2, 1, 36, 0) });
      paths.push({ name: "eye", width: 11, dark: 1.2, points: ellipsePoints(tx + 0.12 * rr, ty - 0.10 * rr, 8, 8, 0, 1, 24, 0) });
    }
    // Keep the silhouette on top of the fill and interior lines.
    paths.push({ name: "outline", width: 17, points: closedSpline(px(BODY_FRAC), 16) });
    return paths;
  }

  window.SnailEngine = {
    createPaper,
    renderStroke,
    renderBrushStroke,
    createSnailMask,
    getSnailPaths
  };
})();
