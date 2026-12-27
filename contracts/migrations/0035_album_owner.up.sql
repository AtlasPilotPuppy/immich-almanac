-- Whose an album is follows a rule of this server, not who happened to click: approved_by is the person in whose name it is made,
-- asked_by the one who said yes.
ALTER TABLE almanac.trip ADD COLUMN asked_by uuid;
UPDATE almanac.trip SET asked_by = approved_by;
