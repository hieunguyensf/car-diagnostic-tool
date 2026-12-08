CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL);

CREATE TABLE settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL);

CREATE TABLE vehicles (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  profile_json TEXT NOT NULL,
  vin TEXT,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);

CREATE TABLE odometer_anchors (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  anchor_km REAL NOT NULL,
  anchor_ts INTEGER NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('initial','user_correction','calibration')),
  est_km_at_anchor REAL,
  correction_factor REAL,
  note TEXT
);

CREATE TABLE trips (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  started_at INTEGER NOT NULL,
  ended_at INTEGER,
  status TEXT NOT NULL CHECK (status IN ('active','ended','aborted')),
  data_source TEXT NOT NULL CHECK (data_source IN ('live','sim','replay')),
  distance_km_raw REAL NOT NULL DEFAULT 0,
  distance_km REAL NOT NULL DEFAULT 0,
  gap_s REAL NOT NULL DEFAULT 0,
  gap_unaccounted_km REAL NOT NULL DEFAULT 0,
  gap_count INTEGER NOT NULL DEFAULT 0,
  duration_s REAL NOT NULL DEFAULT 0,
  moving_s REAL NOT NULL DEFAULT 0,
  idle_s REAL NOT NULL DEFAULT 0,
  fuel_l REAL,
  fuel_method TEXT,
  avg_speed_kph REAL, max_speed_kph REAL, max_rpm REAL, max_coolant_c REAL,
  capture_file TEXT,
  notes TEXT,
  include_in_lifetime INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_trips_vehicle_start ON trips(vehicle_id, started_at);

CREATE TABLE samples (
  trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  ts INTEGER NOT NULL,
  key TEXT NOT NULL,
  value REAL NOT NULL,
  PRIMARY KEY (trip_id, ts, key)
) WITHOUT ROWID;

CREATE TABLE fillups (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  ts INTEGER NOT NULL,
  volume_l REAL NOT NULL,
  full_tank INTEGER NOT NULL DEFAULT 1,
  odometer_km_est REAL, odometer_km_user REAL,
  price_total REAL, note TEXT
);

CREATE TABLE maintenance_items (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  name TEXT NOT NULL, category TEXT,
  interval_km REAL, interval_months INTEGER,
  notes TEXT, manual_query TEXT,
  manual_pinned_chunk_id INTEGER,
  active INTEGER NOT NULL DEFAULT 1,
  last_alert_status TEXT
);
CREATE TABLE maintenance_events (
  id INTEGER PRIMARY KEY,
  item_id INTEGER NOT NULL REFERENCES maintenance_items(id) ON DELETE CASCADE,
  performed_at INTEGER NOT NULL,
  odometer_km REAL,
  odometer_is_estimate INTEGER NOT NULL DEFAULT 1,
  cost REAL, parts TEXT, notes TEXT
);

CREATE TABLE dtc_events (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  ts INTEGER NOT NULL,
  code TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('stored','pending')),
  trip_id INTEGER REFERENCES trips(id),
  freeze_frame_json TEXT,
  first_seen INTEGER NOT NULL, last_seen INTEGER NOT NULL,
  cleared_at INTEGER
);
CREATE TABLE clear_audit (
  id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, vehicle_id INTEGER,
  dtcs_json TEXT NOT NULL, freeze_frame_json TEXT, readiness_json TEXT,
  confirmed_text TEXT NOT NULL, result TEXT NOT NULL, error TEXT
);

CREATE TABLE readiness_snapshots (
  id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL, ts INTEGER NOT NULL,
  mil INTEGER, dtc_count INTEGER, ignition_type TEXT,
  monitors_json TEXT NOT NULL,
  warmups_since_clear INTEGER, km_since_clear REAL,
  verdict_json TEXT
);

CREATE TABLE anomaly_events (
  id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL, trip_id INTEGER, ts INTEGER NOT NULL,
  rule_id TEXT NOT NULL, severity TEXT NOT NULL CHECK (severity IN ('info','watch','warn')),
  message TEXT NOT NULL, evidence_json TEXT NOT NULL, manual_query TEXT,
  acknowledged_at INTEGER, last_seen INTEGER, cleared_at INTEGER
);

CREATE TABLE manuals (
  id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL, title TEXT, file_path TEXT NOT NULL,
  sha256 TEXT NOT NULL, page_count INTEGER, text_pages INTEGER,
  status TEXT NOT NULL CHECK (status IN ('new','indexing','ready','needs_ocr','error')),
  error TEXT, indexed_at INTEGER, pages_done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE manual_pages (manual_id INTEGER NOT NULL REFERENCES manuals(id) ON DELETE CASCADE,
  page_no INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY (manual_id, page_no));
CREATE TABLE manual_chunks (
  id INTEGER PRIMARY KEY, manual_id INTEGER NOT NULL REFERENCES manuals(id) ON DELETE CASCADE,
  page_start INTEGER NOT NULL, page_end INTEGER NOT NULL,
  heading TEXT, text TEXT NOT NULL,
  has_torque INTEGER NOT NULL DEFAULT 0,
  dtc_codes TEXT
);

CREATE TABLE dtc_manual_links (
  code TEXT NOT NULL, manual_id INTEGER NOT NULL, chunk_id INTEGER NOT NULL REFERENCES manual_chunks(id) ON DELETE CASCADE,
  score REAL NOT NULL, pinned INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL CHECK (source IN ('auto','user')),
  page_start INTEGER, heading TEXT,
  PRIMARY KEY (code, chunk_id)
);

CREATE TABLE manual_embeddings (chunk_id INTEGER PRIMARY KEY REFERENCES manual_chunks(id) ON DELETE CASCADE,
  model TEXT NOT NULL, dim INTEGER NOT NULL, vec BLOB NOT NULL);

CREATE TABLE checklists (id INTEGER PRIMARY KEY, vehicle_id INTEGER, name TEXT NOT NULL, kind TEXT NOT NULL,
  template_id TEXT, sort INTEGER DEFAULT 0);
CREATE TABLE checklist_items (id INTEGER PRIMARY KEY, checklist_id INTEGER NOT NULL REFERENCES checklists(id) ON DELETE CASCADE,
  label TEXT NOT NULL, detail TEXT, qty INTEGER, sort INTEGER DEFAULT 0, archived INTEGER DEFAULT 0);
CREATE TABLE checklist_runs (id INTEGER PRIMARY KEY, checklist_id INTEGER NOT NULL REFERENCES checklists(id), started_at INTEGER NOT NULL,
  completed_at INTEGER, note TEXT);
CREATE TABLE checklist_run_items (run_id INTEGER NOT NULL REFERENCES checklist_runs(id) ON DELETE CASCADE,
  item_id INTEGER NOT NULL REFERENCES checklist_items(id), checked INTEGER NOT NULL DEFAULT 0, note TEXT, PRIMARY KEY (run_id,item_id));
CREATE TABLE tire_setups (id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL, label TEXT NOT NULL,
  front_kpa REAL, rear_kpa REAL, tire_size TEXT, notes TEXT, updated_at INTEGER NOT NULL);
