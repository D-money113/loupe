// Bundles the web page into ../backend/static, where the Python server serves it.
import { cp, mkdir, rm } from "node:fs/promises";
import * as esbuild from "esbuild";

const out = "../backend/static";
const watch = process.argv.includes("--watch");
await rm(out, { recursive: true, force: true });
await mkdir(out, { recursive: true });
await cp("public", out, { recursive: true });

const options = {
  entryPoints: { app: "src/main.tsx" },
  bundle: true,
  outdir: out,
  format: "esm",
  target: ["es2022", "safari16"],
  minify: !watch,
  sourcemap: watch,
  external: ["/fonts/*"],
  define: { "process.env.NODE_ENV": watch ? '"development"' : '"production"' },
  logLevel: "info",
};
if (watch) await (await esbuild.context(options)).watch();
else await esbuild.build(options);
