-- One row for every bot a visitor had written. The bot itself is not here, nor what the visitor
-- asked for: both only exist in their browser. This table is for counting.
CREATE TABLE bots (
  id TEXT PRIMARY KEY,
  visitor TEXT NOT NULL,             -- a random number from a signed cookie
  network TEXT NOT NULL,             -- a scrambled internet address, different every day
  day TEXT NOT NULL,                 -- UTC, like 2026-12-25
  model TEXT NOT NULL,
  requests INTEGER NOT NULL DEFAULT 1 -- the first attempt and the fixes after it
);
CREATE INDEX bots_by_visitor ON bots (visitor);
CREATE INDEX bots_by_network ON bots (network, day);

-- One row for every request to a model, written before it is sent.
CREATE TABLE requests (
  id INTEGER PRIMARY KEY,
  bot TEXT NOT NULL,
  day TEXT NOT NULL,
  dollars REAL NOT NULL,             -- the most it can cost, until the real price is known
  settled INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX requests_by_day ON requests (day);
