// Copies Python for the browser into the website, so visitors don't load it from somebody else's server.
import { copyFileSync, mkdirSync, readdirSync } from "node:fs";

const from = new URL("../node_modules/pyodide/", import.meta.url);
const to = new URL("../public/pyodide/", import.meta.url);
const wanted = /^(pyodide\.mjs|pyodide\.asm\.(m?js|wasm)|python_stdlib\.zip|pyodide-lock\.json)$/;

mkdirSync(to, { recursive: true });
for (const name of readdirSync(from)) {
  if (wanted.test(name)) copyFileSync(new URL(name, from), new URL(name, to));
}
