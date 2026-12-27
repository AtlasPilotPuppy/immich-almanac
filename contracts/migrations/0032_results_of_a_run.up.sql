-- Which run an answer, a score or a text is of, and why a provider refused a request.
ALTER TABLE almanac.answer ADD COLUMN work_id bigint REFERENCES almanac.work(id);
ALTER TABLE almanac.photo_score ADD COLUMN work_id bigint REFERENCES almanac.work(id);
ALTER TABLE almanac.caption_text ADD COLUMN work_id bigint REFERENCES almanac.work(id);
ALTER TABLE almanac.model_call ADD COLUMN problem text, ADD COLUMN job_id bigint;
-- Until now only the time tells. Runs never overlap.
UPDATE almanac.answer a SET work_id = w.id FROM almanac.work w WHERE a.source <> 'person' AND a.created_at BETWEEN w.went_at AND COALESCE(w.ended_at, now());
UPDATE almanac.photo_score s SET work_id = w.id FROM almanac.work w WHERE s.draft IS NOT NULL AND s.scored_at BETWEEN w.went_at AND COALESCE(w.ended_at, now());
UPDATE almanac.caption_text t SET work_id = w.id FROM almanac.work w WHERE t.created_at BETWEEN w.went_at AND COALESCE(w.ended_at, now());
CREATE INDEX answer_work_idx ON almanac.answer (work_id) WHERE work_id IS NOT NULL;
CREATE INDEX photo_score_work_idx ON almanac.photo_score (work_id) WHERE work_id IS NOT NULL;
CREATE INDEX caption_text_work_idx ON almanac.caption_text (work_id) WHERE work_id IS NOT NULL;
