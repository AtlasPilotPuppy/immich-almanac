-- Who writes: every text has a voice, and the wording it was asked with. What stops a caption is said, not silent.
ALTER TABLE almanac.caption_text ADD COLUMN voice text NOT NULL DEFAULT 'plain';
ALTER TABLE almanac.caption_text ADD COLUMN prompt text NOT NULL DEFAULT '';  -- hash of rules, task and voice; another one is written again
ALTER TABLE almanac.caption ADD COLUMN names boolean NOT NULL DEFAULT false;  -- the writer is told first names, not P1 and P2
ALTER TABLE almanac.caption ADD COLUMN signs boolean NOT NULL DEFAULT false;  -- and all words on signs, not only harmless ones
ALTER TABLE almanac.caption ADD COLUMN stopped text;                          -- why it was not written, for the page
