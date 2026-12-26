-- What a vision model thinks of a photo a person is asked to judge, in the form of an answer. The person corrects it.
ALTER TABLE almanac.quality_task ADD COLUMN draft jsonb, ADD COLUMN drafted_by text;
