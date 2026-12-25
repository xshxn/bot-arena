# Results

The short version is in the [README](../README.md).

## Bots that improve themselves

Two bots from each model went through ten generations. In each one, the model reads reports on its
bot's losses and its own earlier notes, says why it thinks the bot loses, and rewrites it. The new
version replaces the old one only if it wins significantly more than half of 100 matches between
them and does not do significantly worse against the other bots. 11 of 40 rewrites passed. The
whole run took 3.5 hours on a laptop and cost $0.08.

![Rating of each bot by generation](evolution.svg)

Every rating went up, but a rating also rises when a bot gets better at beating its own relatives.
So the first and last versions also played 120 games each on new maps against the four strongest
hand-written bots, which never change and whose code the models never see:

| Bot | Games won, first version | Last version | Verdict |
|---|---|---|---|
| `claude-haiku-5-5-1` | 39 of 120 | 74 | stronger |
| `claude-haiku-5-5-2` | 50 | 81 | stronger |
| `gpt-6-luna-1` | 70 | 75 | no clear change (p = 0.42) |
| `gpt-6-luna-2` | 66 | 50 | probably weaker (p = 0.01) |

So self-improvement worked for the two bots that started out weakest. The other two gained rating
without getting better against these four: small losses against other bots can slip through the
test and add up. No version caught up with `collector_bot`. With two bots per model, this doesn't
show that one model is better at improving than the other.

## What makes them improve?

The same six bots, three from each model, went through five generations three times. Only one
thing changed between the runs:

- **A: control.** The loop described above.
- **B: stricter test.** A new version must also be clearly better against bots that never change.
- **C: no loss reports.** The model sees only its results and scores, not why it lost.

Three hand-written bots were held out: the evolving bots never met them. At the end, the first and
last version of each bot played 120 games against them on the same maps.

![Exam games won by each bot before and after each run](experiments/exam.svg)

- **Self-improvement generalizes.** In A and B, all six bots got clearly stronger against opponents
  they had never met. In C, four of six did.
- **The stricter test made no clear difference.** B won 28 more exam games than A out of 720, but
  only three of six bots did better (p = 0.50).
- **Whether loss reports help is still open.** Without them, 7 of 28 rewrites were kept instead of
  13, and the bots won 46 fewer exam games. But two of the six did better without reports, so this
  could easily be luck (p = 0.78).

The comparisons between runs count each bot as one observation, however many games it played. Six
bots can only show large effects, so "no clear difference" doesn't mean "no difference".

![Which rewrites were kept in each generation](experiments/rewrites.svg)

![Exam games gained by each bot against the cost of its rewrites](experiments/cost.svg)

- **Luna was cheaper for a similar gain:** 34 more exam games per bot for 0.69 cents, against 37
  for 1.04 cents with Haiku. All three runs together cost $0.16.
- **The code almost always worked.** Only 3 of the 87 replies failed: one had no complete code
  block, and two were bots that played worse than random. None crashed or timed out.

All numbers are in [results.json](experiments/results.json).

## Bots written by LLMs

Claude Haiku 5.5 and GPT 6 Luna each wrote three bots from the rules and one example, the random
bot. Then they played a 480-match season against the ten hand-written bots below:

| Model | Places (of 16) | Average score | Matches won | Cost per bot |
|---|---|---|---|---|
| GPT 6 Luna | 2, 4, 9 | 24.1 | 126 of 180 | $0.0009 |
| Claude Haiku 5.5 | 6, 7, 10 | 16.3 | 96 of 180 | $0.0010 |

None of them had a failed turn, and none finished above `collector_bot`. Three bots per model is a
small sample, so this is a hint about the models, not proof.

## Baselines

Ten hand-written bots, each with a different strategy, after a 540-match season:

| # | Bot | Strategy | Score | Won |
|---|---|---|---|---|
| 1 | `collector_bot` | gathers energy until its army is full, then paints | 38.0 | 100 of 108 |
| 2 | `blocker_bot` | parks a unit on the enemy's home so it can't build | 32.2 | 89 |
| 3 | `greedy_bot` | takes the most valuable cell nearby | 27.9 | 80 |
| 4 | `spreader_bot` | gives each unit its own area | 24.8 | 73 |
| 5 | `raider_bot` | goes for enemy paint first | 16.2 | 52 |
| 6 | `defender_bot` | keeps its own half painted | 16.1 | 52 |
| 7 | `sweeper_bot` | sweeps rows like a lawnmower | 12.5 | 44 |
| 8 | `trio_bot` | never builds | 3.1 | 25 |
| 9 | `wanderer_bot` | walks straight, turns at random | 2.4 | 24 |
| 10 | `random_bot` | moves at random | -18.4 | 1 |

The score is a cautious skill estimate: skill minus three times the uncertainty. A second season
on different seeds gave the same ranking.

The engine is checked for fairness: when both players make mirror-image moves, every game
must end in a draw.
