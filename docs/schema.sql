-- FridgeASSIST 2.0 : PostgreSQL 16 reference schema (Alembic is the source of truth in code)
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email citext NOT NULL UNIQUE,
  password_hash text NOT NULL,
  display_name text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 80),
  tz text NOT NULL DEFAULT 'UTC',
  role text NOT NULL DEFAULT 'user' CHECK (role IN ('user','admin')),
  share_for_training boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);

CREATE TABLE refresh_tokens (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  family_id uuid NOT NULL,
  token_hash bytea NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  replaced_by uuid REFERENCES refresh_tokens(id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_refresh_family ON refresh_tokens(family_id);

CREATE TABLE households (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
  tz text NOT NULL DEFAULT 'UTC',
  quiet_start time NOT NULL DEFAULT '22:00',
  quiet_end time NOT NULL DEFAULT '07:00',
  expiring_days int NOT NULL DEFAULT 2 CHECK (expiring_days BETWEEN 0 AND 14),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE household_members (
  household_id uuid NOT NULL REFERENCES households(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN ('owner','member')),
  joined_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (household_id, user_id)
);

CREATE TABLE household_invites (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES households(id) ON DELETE CASCADE,
  email citext NOT NULL,
  token_hash bytea NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL,
  used_at timestamptz
);

CREATE TABLE storage_locations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES households(id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('fridge','freezer','pantry','other')),
  name text NOT NULL
);

CREATE TABLE shelf_life_reference (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_id text NOT NULL,
  name text NOT NULL,
  category text,
  keywords text[] NOT NULL DEFAULT '{}',
  pantry_min_days int, pantry_max_days int,
  fridge_min_days int, fridge_max_days int,
  freezer_min_days int, freezer_max_days int,
  fridge_opened_min_days int, fridge_opened_max_days int,
  tips text,
  source_version text NOT NULL,
  UNIQUE (source_id, source_version)
);
CREATE INDEX ix_shelf_keywords ON shelf_life_reference USING gin (keywords);

CREATE TABLE model_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL CHECK (name IN ('item_det','produce_cls')),
  version text NOT NULL,
  sha256 text NOT NULL,
  metrics jsonb NOT NULL DEFAULT '{}',
  licence_note text,
  is_active boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (name, version)
);
CREATE UNIQUE INDEX ux_model_active ON model_versions(name) WHERE is_active;

CREATE TABLE images (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES households(id) ON DELETE CASCADE,
  uploader_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
  storage_key text NOT NULL UNIQUE,
  sha256 text NOT NULL,
  width int NOT NULL CHECK (width > 0),
  height int NOT NULL CHECK (height > 0),
  expires_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE food_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES households(id) ON DELETE CASCADE,
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
  category text,
  qty numeric(8,2) NOT NULL DEFAULT 1 CHECK (qty > 0),
  unit text NOT NULL DEFAULT 'pcs',
  location text NOT NULL DEFAULT 'fridge' CHECK (location IN ('fridge','freezer','pantry','other')),
  purchase_date date,
  opened_at timestamptz,
  cooked boolean NOT NULL DEFAULT false,
  expiry_date date,
  expiry_source text CHECK (expiry_source IN ('foodkeeper','user','label')),
  reference_id uuid REFERENCES shelf_life_reference(id) ON DELETE SET NULL,
  status text NOT NULL DEFAULT 'ok' CHECK (status IN ('ok','expiring_soon','expired','looks_spoiled','consumed','discarded')),
  notes text,
  version int NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_items_household_status ON food_items(household_id, status);
CREATE INDEX ix_items_expiry_active ON food_items(household_id, expiry_date) WHERE status IN ('ok','expiring_soon');

CREATE TABLE item_events (
  id bigserial PRIMARY KEY,
  item_id uuid NOT NULL REFERENCES food_items(id) ON DELETE CASCADE,
  type text NOT NULL CHECK (type IN ('added','moved','opened','consumed','discarded_spoiled','discarded_other','assessment','edited')),
  actor_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
  meta jsonb NOT NULL DEFAULT '{}',
  ts timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_events_item_ts ON item_events(item_id, ts DESC);

CREATE TABLE assessments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_id uuid NOT NULL REFERENCES food_items(id) ON DELETE CASCADE,
  image_id uuid REFERENCES images(id) ON DELETE SET NULL,
  label text NOT NULL CHECK (label IN ('looks_fresh','looks_spoiled','not_sure','not_applicable')),
  p_spoiled real CHECK (p_spoiled BETWEEN 0 AND 1),
  model_version_id uuid REFERENCES model_versions(id),
  ts timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_assess_item_ts ON assessments(item_id, ts DESC);

CREATE TABLE scans (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES households(id) ON DELETE CASCADE,
  image_id uuid REFERENCES images(id) ON DELETE SET NULL,
  source text NOT NULL CHECK (source IN ('phone','device')),
  created_by uuid REFERENCES users(id) ON DELETE SET NULL,
  confirmed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE scan_proposals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  scan_id uuid NOT NULL REFERENCES scans(id) ON DELETE CASCADE,
  bbox real[4],
  item_guess text,
  item_conf real CHECK (item_conf BETWEEN 0 AND 1),
  alternatives jsonb NOT NULL DEFAULT '[]',
  label text CHECK (label IN ('looks_fresh','looks_spoiled','not_sure','not_applicable')),
  p_spoiled real CHECK (p_spoiled BETWEEN 0 AND 1),
  suggested_expiry date,
  accepted boolean
);

CREATE TABLE devices (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES households(id) ON DELETE CASCADE,
  name text NOT NULL,
  secret_enc bytea,
  enroll_code_hash bytea,
  enroll_expires_at timestamptz,
  active boolean NOT NULL DEFAULT true,
  last_seen_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE device_captures (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  device_id uuid NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  image_id uuid REFERENCES images(id) ON DELETE SET NULL,
  nonce text NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (device_id, nonce)
);

CREATE TABLE alerts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES households(id) ON DELETE CASCADE,
  item_id uuid REFERENCES food_items(id) ON DELETE CASCADE,
  rule text NOT NULL CHECK (rule IN ('expiring_soon','expired','visual_spoiled','device_offline')),
  local_date date NOT NULL,
  level text NOT NULL CHECK (level IN ('info','warning','danger')),
  message text NOT NULL,
  ack_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (item_id, rule, local_date)
);
CREATE INDEX ix_alerts_household_created ON alerts(household_id, created_at DESC);

CREATE TABLE notification_channels (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('inapp','webpush','email','telegram')),
  endpoint_enc bytea,
  verified boolean NOT NULL DEFAULT false,
  enabled boolean NOT NULL DEFAULT true
);
CREATE TABLE alert_deliveries (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  alert_id uuid NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
  channel_id uuid NOT NULL REFERENCES notification_channels(id) ON DELETE CASCADE,
  status text NOT NULL CHECK (status IN ('pending','sent','failed','suppressed')),
  attempts int NOT NULL DEFAULT 0,
  last_error text,
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE corrections (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_id uuid REFERENCES food_items(id) ON DELETE CASCADE,
  proposal_id uuid REFERENCES scan_proposals(id) ON DELETE CASCADE,
  attribute text NOT NULL CHECK (attribute IN ('item_class','state','expiry')),
  old_value text,
  new_value text NOT NULL,
  status text NOT NULL DEFAULT 'quarantined' CHECK (status IN ('quarantined','approved','rejected')),
  share_ok boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE audit_log (
  id bigserial PRIMARY KEY,
  user_id uuid REFERENCES users(id) ON DELETE SET NULL,
  device_id uuid REFERENCES devices(id) ON DELETE SET NULL,
  event text NOT NULL,
  ip_hash text,
  meta jsonb NOT NULL DEFAULT '{}',
  ts timestamptz NOT NULL DEFAULT now()
);

-- Row-Level Security example (household scoping, defence in depth)
ALTER TABLE food_items ENABLE ROW LEVEL SECURITY;
CREATE POLICY items_household ON food_items
  USING (household_id IN (SELECT household_id FROM household_members
                          WHERE user_id = current_setting('app.user_id')::uuid));
