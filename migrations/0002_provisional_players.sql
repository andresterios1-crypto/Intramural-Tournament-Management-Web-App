CREATE TABLE IF NOT EXISTS provisional_player (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_id INTEGER NOT NULL REFERENCES team(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    suggested_username TEXT NOT NULL DEFAULT '',
    claim_hash TEXT NOT NULL UNIQUE,
    claim_expires_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS provisional_player_team_idx ON provisional_player(team_id);

CREATE VIEW IF NOT EXISTS team_roster_slot AS
    SELECT team_id FROM team_member
    UNION ALL
    SELECT team_id FROM provisional_player;
