CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'staff'))
);

CREATE TABLE IF NOT EXISTS generators (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS bookings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    client_name  TEXT NOT NULL,
    phone        TEXT NOT NULL DEFAULT '',
    date         TEXT NOT NULL,                 -- YYYY-MM-DD
    shift        TEXT NOT NULL CHECK (shift IN ('Morning', 'Evening', 'Full Day')),
    generator_id INTEGER NOT NULL REFERENCES generators(id),
    rent         INTEGER NOT NULL CHECK (rent > 0),
    paid         INTEGER NOT NULL DEFAULT 0 CHECK (paid >= 0),
    created_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_bookings_slot ON bookings (generator_id, date);
