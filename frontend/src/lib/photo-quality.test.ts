import { expect, test } from "vitest";
import { photoAdvice } from "./photo-quality";

test("distinguishes resolution, exposure and visible detail", () => {
  const frame = (value: (i: number) => number) =>
    Uint8ClampedArray.from({length: 32 * 32 * 4}, (_, i) => value(Math.floor(i / 4)));
  const check = (value: (i: number) => number) => photoAdvice(1024, 768, frame(value), 32);
  expect(photoAdvice(300, 240, frame(() => 100), 32)).toMatch(/resolution/);
  expect(check(() => 10)).toMatch(/dark/);
  expect(check(() => 245)).toMatch(/bright/);
  expect(check(() => 115)).toMatch(/Little detail/);
  expect(check(i => i % 2 ? 60 : 180)).toMatch(/look good/);
});
