-- Alert sign-ups. Lives in Cloudflare D1 (private), never in the public repo.
CREATE TABLE IF NOT EXISTS subs (
  addr      TEXT PRIMARY KEY,        -- push endpoint URL, or email address (lower case)
  kind      TEXT NOT NULL,           -- 'push' | 'email'
  keys      TEXT,                    -- push: {"p256dh": ..., "auth": ...}
  zone      TEXT NOT NULL,           -- area id from zones.json
  town      TEXT,                    -- optional town inside the area
  token     TEXT NOT NULL UNIQUE,    -- unsubscribe link token (stable)
  confirmed INTEGER NOT NULL DEFAULT 0,
  ctoken    TEXT UNIQUE,             -- email: confirm link token (cleared once used)
  pzone     TEXT,                    -- email: area change waiting for confirmation
  ptown     TEXT,
  created   INTEGER NOT NULL,        -- unix seconds
  updated   INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS subs_zone ON subs (zone);
-- Sign-up rate limits (hashed IP or email -> count in the current hour)
CREATE TABLE IF NOT EXISTS limits (
  k     TEXT PRIMARY KEY,
  n     INTEGER NOT NULL,
  reset INTEGER NOT NULL
);
