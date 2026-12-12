// The instant photo check (src/portal/photo-quality.ts). Run with: npm test
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import ts from "typescript";

// This Node has no TypeScript support: transpile the module (it has no imports) and load it from memory.
const source = readFileSync(new URL("../src/portal/photo-quality.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } });
const { assessPixels, BLUR_LIMIT, DARK_MEAN, MIN_SIDE, sharpness } =
  await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

const W = 128;
const H = 96;

/** An RGBA image from a grey level per pixel. */
function image(level) {
  const rgba = new Uint8ClampedArray(W * H * 4);
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const g = level(x, y);
      rgba.set([g, g, g, 255], (y * W + x) * 4);
    }
  }
  return rgba;
}

// A detailed scene: fixed pseudo-random noise around mid grey, like a sharp photo's texture.
let seed = 7;
const noise = Array.from({ length: W * H }, () => ((seed = (seed * 16807) % 2147483647) % 120) + 70);
const sharp = image((x, y) => noise[y * W + x]);
// The same scene blurred: each pixel is the mean of a 9x9 block around it.
const blurred = image((x, y) => {
  let sum = 0;
  let n = 0;
  for (let dy = -4; dy <= 4; dy++) {
    for (let dx = -4; dx <= 4; dx++) {
      const xx = Math.min(W - 1, Math.max(0, x + dx));
      const yy = Math.min(H - 1, Math.max(0, y + dy));
      sum += noise[yy * W + xx];
      n++;
    }
  }
  return sum / n;
});
const big = [1600, 1200];

test("a sharp, bright, large photo passes", () => {
  assert.equal(assessPixels(sharp, W, H, ...big), null);
});

test("a blurred photo is called blurry", () => {
  assert.equal(assessPixels(blurred, W, H, ...big), "too_blurry");
});

test("a dark photo is called dark, before blurry (the server's order)", () => {
  const dark = image((x, y) => Math.round(noise[y * W + x] / 6));
  assert.equal(assessPixels(dark, W, H, ...big), "too_dark");
});

test("the darkness limit is the server's", () => {
  assert.equal(DARK_MEAN, 45);
  const justDark = image((x, y) => ((x + y) % 2 ? 40 : 48)); // mean 44
  const justLight = image((x, y) => ((x + y) % 2 ? 42 : 50)); // mean 46, very sharp
  assert.equal(assessPixels(justDark, W, H, ...big), "too_dark");
  assert.equal(assessPixels(justLight, W, H, ...big), null);
});

test("a photo under 640 px on its short side is too small", () => {
  assert.equal(MIN_SIDE, 640);
  assert.equal(assessPixels(sharp, W, H, 800, 600), "too_small");
  assert.equal(assessPixels(sharp, W, H, 800, 640), null);
});

test("a blank photo is left to the server, not called blurry", () => {
  assert.equal(assessPixels(image(() => 128), W, H, ...big), null);
});

test("sharpness is the variance of the 4-neighbour Laplacian, as on the server", () => {
  // 4x4 grey image; photo_content.sharpness gives 3168.75 for it.
  const grey = Float32Array.from([10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 250, 130, 140, 150, 160]);
  assert.equal(sharpness(grey, 4, 4), 3168.75);
  assert.ok(sharpness(grey, 2, 2) === 0);
  assert.ok(BLUR_LIMIT > 34 && BLUR_LIMIT < 411, "between the blurred and the sharp sample photos");
});
