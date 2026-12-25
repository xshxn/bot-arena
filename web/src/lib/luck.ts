/** One way the signs could have fallen: which differences are turned around, and the new total. */
export type Flip = { flipped: number; total: number };

/** If two runs were equally good, each bot's difference could just as well have gone the other way.
 *  This gives every combination. Bit i of `flipped` says whether difference i is turned around. */
export function allFlips(differences: number[]): Flip[] {
  return Array.from({ length: 2 ** differences.length }, (_, flipped) => ({
    flipped,
    total: differences.reduce((sum, d, i) => sum + (flipped & (1 << i) ? -d : d), 0),
  }));
}

/** How many of them give a total at least as far from zero as the real one. */
export function asExtreme(flips: Flip[]): number {
  const real = Math.abs(flips[0].total); // the first one turns nothing around
  return flips.filter((flip) => Math.abs(flip.total) >= real).length;
}
