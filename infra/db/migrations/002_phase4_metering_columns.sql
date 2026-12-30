-- 002: AI latency & metered unit-economics tracking columns on calls & call_transcripts
ALTER TABLE calls ADD COLUMN IF NOT EXISTS ai_turns INTEGER DEFAULT 0;
ALTER TABLE calls ADD COLUMN IF NOT EXISTS avg_latency_ms FLOAT DEFAULT 0.0;
ALTER TABLE calls ADD COLUMN IF NOT EXISTS estimated_cost_usd FLOAT DEFAULT 0.0;
ALTER TABLE call_transcripts ADD COLUMN IF NOT EXISTS latency_ms FLOAT DEFAULT 0.0;
