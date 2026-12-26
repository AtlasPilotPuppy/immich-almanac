-- behind: the better frame of the same picture that stands for this one. tiles: the photos on the contact sheet, in order;
-- kept with an answer too, since "tile 3" means nothing without the sheet the model saw.
ALTER TABLE almanac.moment_asset ADD COLUMN behind uuid;
ALTER TABLE almanac.moment ADD COLUMN tiles uuid[];
ALTER TABLE almanac.answer ADD COLUMN tiles uuid[];
