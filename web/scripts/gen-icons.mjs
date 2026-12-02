// Generates PNG app icons from public/icon.svg (run: npm run icons)
import sharp from "sharp";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const pub = (f) => fileURLToPath(new URL(`../public/${f}`, import.meta.url));
const svg = readFileSync(pub("icon.svg"));
for (const size of [192, 512]) {
  await sharp(svg).resize(size, size).png().toFile(pub(`icon-${size}.png`));
  console.log(`icon-${size}.png`);
}
