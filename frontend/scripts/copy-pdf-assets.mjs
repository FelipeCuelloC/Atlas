import { cpSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const root = dirname(require.resolve("pdfjs-dist/package.json"));
for (const folder of ["cmaps", "standard_fonts", "wasm"]) {
  const target = join("dist", "pdf-assets", folder);
  mkdirSync(target, { recursive: true });
  cpSync(join(root, folder), target, { recursive: true });
}
cpSync(join(root, "LICENSE"), join("dist", "pdf-assets", "LICENSE.txt"));
