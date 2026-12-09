// Advisory checks on a downsampled preview. Thresholds describe the image, not the claim.
export function photoAdvice(width: number, height: number, pixels: Uint8ClampedArray, stride: number) {
  if (Math.min(width, height) < 480) return "Low resolution. Move closer and use the original camera photo.";
  const luma = new Float32Array(pixels.length / 4);
  let dark = 0, light = 0;
  for (let i = 0; i < luma.length; i++) {
    const p = i * 4;
    luma[i] = 0.2126 * pixels[p] + 0.7152 * pixels[p + 1] + 0.0722 * pixels[p + 2];
    if (luma[i] < 38) dark++;
    if (luma[i] > 228) light++;
  }
  if (dark > luma.length * 0.78) return "Too dark to see detail. Retake in even daylight.";
  if (light > luma.length * 0.78) return "Very bright. Change your angle to avoid glare.";
  let energy = 0, count = 0;
  for (let i = stride + 1; i < luma.length - stride; i++) {
    if (i % stride === 0 || i % stride === stride - 1) continue;
    const edge = 4 * luma[i] - luma[i - 1] - luma[i + 1] - luma[i - stride] - luma[i + stride];
    energy += edge * edge;
    count++;
  }
  return energy / Math.max(count, 1) < 45
    ? "Little detail detected. Steady the phone, tap the damage to focus and retake if blurry."
    : "Lighting, resolution and detail look good. Check that the damage itself is visible.";
}
