-- While there is a row in here, no new bots are written: `npm run bots:off` and `npm run bots:on`.
CREATE TABLE pause (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  since TEXT NOT NULL
);
