CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE cases (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  source_type   TEXT NOT NULL DEFAULT 'github_discussions',
  source_ref    TEXT NOT NULL,
  url           TEXT NOT NULL,
  title         TEXT NOT NULL,
  opened_at     TIMESTAMPTZ,
  platform_status TEXT,
  total_comment_count INT,
  fetched_comment_count INT,
  partial_visibility BOOLEAN NOT NULL DEFAULT FALSE,
  ingested_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (source_type, source_ref)
);

CREATE TABLE case_events (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  case_id     UUID NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  author      TEXT,
  author_association TEXT,
  body        TEXT NOT NULL,
  posted_at   TIMESTAMPTZ,
  reactions   JSONB,
  permalink   TEXT,
  ordinal     INT NOT NULL
);

CREATE TABLE extractions (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  case_id         UUID NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  resolution      SMALLINT NOT NULL CHECK (resolution BETWEEN 0 AND 2),
  authority       SMALLINT NOT NULL CHECK (authority BETWEEN 0 AND 2),
  consensus       SMALLINT NOT NULL CHECK (consensus BETWEEN 0 AND 2),
  repetition      SMALLINT NOT NULL CHECK (repetition BETWEEN 0 AND 2),
  durability      SMALLINT NOT NULL CHECK (durability BETWEEN 0 AND 2),
  primary_label   TEXT NOT NULL CHECK (primary_label IN
    ('SETTLED_PRECEDENT','DISPUTED','REVERSED_OR_SUPERSEDED','ONE_OFF','NOISE','WORKAROUND_AS_POLICY')),
  prior_label     TEXT CHECK (prior_label IS NULL OR prior_label IN
    ('SETTLED_PRECEDENT','DISPUTED','REVERSED_OR_SUPERSEDED','ONE_OFF','NOISE','WORKAROUND_AS_POLICY')),
  had_disputed_phase BOOLEAN NOT NULL DEFAULT FALSE,
  confidence      TEXT NOT NULL CHECK (confidence IN ('HIGH','MEDIUM','LOW')),
  confidence_reason TEXT NOT NULL,
  rationale       TEXT NOT NULL,
  surfaceable_summary TEXT NOT NULL,
  partial_visibility BOOLEAN NOT NULL DEFAULT FALSE,
  model           TEXT NOT NULL,
  prompt_version  TEXT NOT NULL,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE precedents (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  case_id       UUID NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  extraction_id UUID NOT NULL REFERENCES extractions(id) ON DELETE CASCADE,
  summary       TEXT NOT NULL,
  surface_tier  TEXT NOT NULL CHECK (surface_tier IN ('CONFIDENT','CAVEATED')),
  embedding     vector(384),
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE queries (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  question    TEXT NOT NULL,
  answer      TEXT,
  precedent_ids UUID[],
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_case_events_case_id ON case_events(case_id);
CREATE INDEX idx_extractions_case_id ON extractions(case_id);
CREATE INDEX idx_precedents_case_id ON precedents(case_id);
