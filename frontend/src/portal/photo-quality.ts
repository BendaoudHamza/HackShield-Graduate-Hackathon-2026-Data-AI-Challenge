/**
 * The instant photo check, done in the browser the moment a photo is taken: too dark, too small or blurry. The
 * server checks the photo again (and looks for the car, the damage, the plate); this one only makes the advice
 * instant. Darkness and size use the server's limits (intake.py), so the two never disagree. The server has no
 * blur rule for a whole photo: BLUR_LIMIT was set on the sample photos (data/car-damage-photos), where a sharp
 * photo scores at least 411 and the same photo slightly blurred at most 34.
 *
 * No imports, so `node --test` can run the tests on it directly.
 */

export type QualityIssue = "too_dark" | "too_small" | "too_blurry";

export const DARK_MEAN = 45; // mean grey level (0-255) under which a photo is too dark: intake.py
export const MIN_SIDE = 640; // pixels on the short side: intake.py
export const BLUR_LIMIT = 60; // variance of the Laplacian, on the photo scaled to 512 px
export const SAMPLE_SIDE = 512; // the photo is scaled to this before it is measured
const BLANK_STDDEV = 3; // a blank photo: left to the server, which says "blank" (a blank photo is not "blurry")

/**
 * Judge a photo from its pixels (RGBA, `width` x `height`, already scaled down) and its real size. Darkness comes
 * first, as on the server: a dark photo also looks blurred, and "too dark" is the useful advice.
 */
export function assessPixels(rgba: ArrayLike<number>, width: number, height: number,
                             naturalWidth: number, naturalHeight: number): QualityIssue | null {
  const grey = new Float32Array(width * height);
  let sum = 0;
  for (let i = 0; i < grey.length; i++) {
    // The same weights as the server's grey conversion (ITU-R 601).
    const g = (rgba[i * 4] * 299 + rgba[i * 4 + 1] * 587 + rgba[i * 4 + 2] * 114) / 1000;
    grey[i] = g;
    sum += g;
  }
  const mean = sum / grey.length;
  if (mean < DARK_MEAN) return "too_dark";
  let spread = 0;
  for (const g of grey) spread += (g - mean) ** 2;
  if (Math.sqrt(spread / grey.length) < BLANK_STDDEV) return null;
  if (Math.min(naturalWidth, naturalHeight) < MIN_SIDE) return "too_small";
  return sharpness(grey, width, height) < BLUR_LIMIT ? "too_blurry" : null;
}

/** Variance of the Laplacian (4 neighbours): low when the photo is blurred. The same formula as photo_content.py. */
export function sharpness(grey: Float32Array, width: number, height: number): number {
  if (width < 3 || height < 3) return 0;
  let n = 0;
  let sum = 0;
  let squares = 0;
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const i = y * width + x;
      const lap = grey[i - 1] + grey[i + 1] + grey[i - width] + grey[i + width] - 4 * grey[i];
      sum += lap;
      squares += lap * lap;
      n++;
    }
  }
  const mean = sum / n;
  return squares / n - mean * mean;
}

/**
 * Check a photo file. Returns the issue, null when the photo is fine, and undefined when the check could not run
 * (an image the browser cannot open, no canvas): then nothing is shown and the customer is never blocked.
 */
export async function quickPhotoCheck(file: Blob): Promise<QualityIssue | null | undefined> {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, SAMPLE_SIDE / Math.max(bitmap.width, bitmap.height));
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    if (!context) return undefined;
    context.drawImage(bitmap, 0, 0, width, height);
    const issue = assessPixels(context.getImageData(0, 0, width, height).data, width, height, bitmap.width, bitmap.height);
    bitmap.close();
    return issue;
  } catch {
    return undefined;
  }
}
