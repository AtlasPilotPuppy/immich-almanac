-- Asked before each paid call and each scored photo, and read from start to end until now.
CREATE INDEX model_call_at_idx ON almanac.model_call (created_at) INCLUDE (cost_usd);
CREATE INDEX model_call_reserved_idx ON almanac.model_call (created_at) WHERE status = 'reserved';
CREATE INDEX photo_score_stopped_idx ON almanac.photo_score (asset_id) WHERE stopped_by IS NOT NULL;
CREATE INDEX photo_score_waiting_idx ON almanac.photo_score (user_id) WHERE draft IS NULL AND stopped_by IS NULL;
