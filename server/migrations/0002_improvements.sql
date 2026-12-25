-- A bot that lost can be improved a few times.
ALTER TABLE bots ADD COLUMN improvements INTEGER NOT NULL DEFAULT 0;
-- Second attempts at the latest improvement, when the new version didn't work.
ALTER TABLE bots ADD COLUMN repairs INTEGER NOT NULL DEFAULT 0;
