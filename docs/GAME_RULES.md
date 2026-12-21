# Territory — Game Rules (v1)

Two players compete to paint the most cells on a grid. Both players act **simultaneously** each turn.

## Board
- Grid of `width × height` cells (default 24 × 24). Coordinates are `(x, y)`, origin top-left.
  `x` grows to the right, `y` grows downward.
- Each cell has a paint value: `-1` (unpainted), `0` (player 0), or `1` (player 1).
- The board is **point-symmetric**: the mirror of `(x, y)` is `(width-1-x, height-1-y)`.
  Starting positions and energy spawns are always mirrored, so neither player has an advantage.

## Units
- Each unit has a unique integer `id` (never reused) and an `owner` (0 or 1).
- At most one unit per cell.
- Player 0's **home** is `(2, 2)`. Player 1's home is its mirror `(width-3, height-3)`.
- Each player starts with 3 units: on its home cell, and one step toward the board's
  center from home in x and in y (for player 0: `(2,2)`, `(3,2)`, `(2,3)`; player 1 mirrored).
- Starting cells are painted in the owner's color.

## Energy
- Energy cells appear on the board. A unit standing on an energy cell after movement (whether
  it moved there or stayed) collects it: the energy cell disappears and its owner's energy
  count goes up by 1.
- At game start, 2 mirrored pairs of energy cells are placed.
- Every 5 turns, 1 new mirrored pair is placed, unless that would make more than 10 energy
  cells on the board.
- New energy cells only go on cells with no unit and no energy (and the same for its mirror cell).
  If no valid cell exists, nothing spawns.

## Actions (per turn, per player)
- For each of its units: one of `N`, `S`, `E`, `W`, `STAY`. (`N` = y−1, `S` = y+1, `E` = x+1, `W` = x−1)
- Optionally `build: true`.
- A unit with no action, an unknown action, or an id it doesn't own is treated as `STAY`.

## Turn order
1. **Move** — all units move simultaneously (see Movement).
2. **Paint** — every unit paints the cell it stands on in its owner's color (this can overwrite the enemy's paint).
3. **Collect** — units standing on energy cells collect them.
4. **Build** — if a player requested a build, has ≥ 3 energy, has fewer than 12 units, and its
   home cell is empty: a new unit appears on home, home is painted, energy −3.
   Otherwise nothing happens and no energy is spent.
5. The turn counter increases by 1.
6. **Spawn energy** — if the new turn number is a multiple of 5.

## Movement (simultaneous)
Each unit has a target cell (its current cell if `STAY`). A move fails, and the unit stays
where it is, if:
- the target is off the board, or
- two or more units have the same target (all of them fail: they "bounce"), or
- two units would swap cells (both fail), or
- the target is occupied by a unit that is not moving out (including one whose own move failed).

Failures can cascade: when one unit fails, units moving into its cell also fail.
Resolution repeats until nothing changes. Moves that survive happen all at once, so a
"train" of units moving in a line, or a loop of units rotating (e.g. 4 units turning
around a 2×2 square), all succeed.

## End of game
- The game ends after 300 turns.
- Score = number of cells painted in your color. Higher score wins; equal scores are a draw.

## What a bot sees
Each turn a bot receives the full game state (there's no hidden information) and its own
player id.
