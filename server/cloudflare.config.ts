import { bindings, defineConfig } from "cf/config";
import * as entrypoint from "./src/index.ts" with { type: "cf-worker" };

const SITE = "botarena.eshans.me";
// package.json uses the same two numbers to create the tables. Neither is a secret.
const LIVE_DB = "0e899ce6-dead-47a3-bbfe-2b01db456a13";
const LOCAL_DB = "00000000-0000-4000-8000-000000000000"; // any number will do on a laptop

/** Everything the server needs. Secrets are only named here: `cf` asks for their values. */
export default defineConfig(({ mode }) => {
  const local = mode === "development";
  return {
    accountId: "b11f07b6668755f48e6bdab2f56ebb41", // an address, not a secret
    worker: {
      name: "bot-arena",
      entrypoint,
      domains: local ? [] : [SITE], // the only address: none at workers.dev
      workersDev: false,
      previewUrls: false,
      compatibilityDate: "2026-12-20",
      assets: { runWorkerFirst: ["/api/*"], notFoundHandling: "404-page" },
      observability: { enabled: true, traces: { enabled: true } },
      env: {
        ASSETS: bindings.assets(),
        DB: bindings.d1({ id: local ? LOCAL_DB : LIVE_DB }),
        MODEL_URL: bindings.text("https://opencode.ai/inference/openai/v1"),
        DAILY_BUDGET: bindings.text("0.25"), // dollars; 0 switches new bots off
        // On a laptop: Cloudflare's test key, which accepts everyone and says it's example.com.
        TURNSTILE_SITEKEY: bindings.text(local ? "1x00000000000000000000AA" : "0x4AAAAAAHBMLNPAsnLzR_RB"),
        TURNSTILE_HOSTNAMES: bindings.text(local ? "example.com" : SITE),
        TURNSTILE_SECRET: bindings.secret(),
        OPENCODE_API_KEY: bindings.secret(),
        COOKIE_KEY: bindings.secret(),
      },
    },
  };
});
