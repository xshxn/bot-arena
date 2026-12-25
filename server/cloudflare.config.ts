import { bindings, defineConfig } from "cf/config";
import * as entrypoint from "./src/index.ts" with { type: "cf-worker" };

// Any number will do on a laptop. package.json uses the same one to create the tables.
const LOCAL_DB = "00000000-0000-4000-8000-000000000000";

/** Everything the server needs. Secrets are only named here: `cf` asks for their values. */
export default defineConfig(({ mode }) => {
  const local = mode === "development";
  return {
    worker: {
      name: "bot-arena",
      entrypoint,
      compatibilityDate: "2026-12-20",
      assets: { runWorkerFirst: ["/api/*"], notFoundHandling: "404-page" },
      observability: { enabled: true, traces: { enabled: true } },
      env: {
        ASSETS: bindings.assets(),
        DB: bindings.d1(local ? { id: LOCAL_DB } : { name: "bot-arena" }),
        MODEL_URL: bindings.text("https://opencode.ai/inference/openai/v1"),
        DAILY_BUDGET: bindings.text("0.25"), // dollars; 0 switches new bots off
        // Cloudflare's test key, which accepts everyone, until the site is online.
        TURNSTILE_SITEKEY: bindings.text("1x00000000000000000000AA"),
        TURNSTILE_HOSTNAMES: bindings.text(local ? "example.com" : ""),
        TURNSTILE_SECRET: bindings.secret(),
        OPENCODE_API_KEY: bindings.secret(),
        COOKIE_KEY: bindings.secret(),
      },
    },
  };
});
