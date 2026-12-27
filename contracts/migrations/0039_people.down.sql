DELETE FROM almanac.lent WHERE state='here';
ALTER TABLE almanac.lent DROP CONSTRAINT lent_state_check;
ALTER TABLE almanac.lent ADD CONSTRAINT lent_state_check CHECK (state IN ('asked','made','back'));
DROP TABLE almanac.not_same;
DROP TABLE almanac.face_name;
DROP TABLE almanac.person_name;
