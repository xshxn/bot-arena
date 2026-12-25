/** Tell visitors apart without knowing who they are.
 *
 *  A visitor is a random number in a cookie. The signature proves that we made it up, so nobody can
 *  invent new visitors by the thousand. Clearing the cookie still works, which is why there is also
 *  a limit for each internet connection. */

const COOKIE = "visitor";
const YEAR = 365 * 24 * 60 * 60;
const text = new TextEncoder();

async function key(secret: string): Promise<CryptoKey> {
  const hash = { name: "HMAC", hash: "SHA-256" };
  return crypto.subtle.importKey("raw", text.encode(secret), hash, false, ["sign", "verify"]);
}

const toHex = (bytes: ArrayBuffer) =>
  Array.from(new Uint8Array(bytes), (byte) => byte.toString(16).padStart(2, "0")).join("");

const fromHex = (hex: string) => Uint8Array.from(hex.match(/../g) ?? [], (pair) => Number.parseInt(pair, 16));

/** The visitor's number, or null if there is no cookie or its signature is wrong. */
export async function readVisitor(request: Request, secret: string): Promise<string | null> {
  const cookies = request.headers.get("cookie") ?? "";
  const found = cookies.match(/(?:^|;\s*)visitor=([0-9a-f-]{36})\.([0-9a-f]{64})(?:;|$)/);
  if (!found) return null;
  // verify() takes the same time for every wrong signature, so it can't be guessed bit by bit.
  const real = await crypto.subtle.verify("HMAC", await key(secret), fromHex(found[2]), text.encode(found[1]));
  return real ? found[1] : null;
}

/** A cookie for a new visitor. Scripts on the page can't read it. */
export async function newVisitor(secret: string, https: boolean): Promise<string> {
  const id = crypto.randomUUID();
  const signature = toHex(await crypto.subtle.sign("HMAC", await key(secret), text.encode(id)));
  const flags = `Path=/api; Max-Age=${YEAR}; HttpOnly; SameSite=Strict${https ? "; Secure" : ""}`;
  return `${COOKIE}=${id}.${signature}; ${flags}`;
}

/** An internet connection, scrambled. The day is mixed in, so days can't be connected either. */
export async function scramble(address: string, day: string, secret: string): Promise<string> {
  const signed = await crypto.subtle.sign("HMAC", await key(secret), text.encode(`${day} ${network(address)}`));
  return toHex(signed).slice(0, 32);
}

/** An IPv6 customer gets a whole block of addresses, so only the first half says who it is. */
export function network(address: string): string {
  if (!address.includes(":")) return address;
  const [head, tail] = address.toLowerCase().split("::");
  const start = head ? head.split(":") : [];
  const end = tail ? tail.split(":") : [];
  const gap = tail === undefined ? 0 : Math.max(0, 8 - start.length - end.length);
  const parts = [...start, ...Array<string>(gap).fill("0"), ...end];
  return parts.slice(0, 4).map((part) => part.replace(/^0+(?=.)/, "")).join(":");
}
