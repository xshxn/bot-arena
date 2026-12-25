/** Cloudflare's check that a visitor is a person. The page gets a token, and only Cloudflare can say
 *  whether it is real. Each token works once. */

const ACTION = "create-bot";
const TEST_HOST = "example.com"; // what Cloudflare's test keys always answer

export async function isPerson(
  token: string,
  address: string,
  secret: string,
  hostnames: string,
): Promise<boolean> {
  const expected = hostnames.split(",").map((name) => name.trim()).filter(Boolean);
  if (!token || token.length > 2048) return false;
  try {
    const answer = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
      method: "POST",
      signal: AbortSignal.timeout(10_000),
      body: new URLSearchParams({ secret, response: token, remoteip: address }),
    });
    if (!answer.ok) return false;
    const result = (await answer.json()) as { success?: boolean; hostname?: string; action?: string };
    if (result.success !== true || !expected.includes(result.hostname ?? "")) return false;
    // Test keys don't report an action. They only count where TEST_HOST is listed: never online.
    return result.action === ACTION || result.hostname === TEST_HOST;
  } catch {
    return false; // when in doubt, no
  }
}
