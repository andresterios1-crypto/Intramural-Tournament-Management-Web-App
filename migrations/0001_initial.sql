-- All tables for the Intramural Tournament app.
-- Runs on local SQLite (python seed.py) and on Cloudflare D1 (wrangler d1 execute).

-- Everyone who signs up. There is no "role" column: captain and organizer
-- depend on the team or tournament. Only admin is a global flag.
CREATE TABLE user (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,          -- pbkdf2:sha256:<iterations>$<salt>$<hash>
    name TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Volleyball, soccer, ...
CREATE TABLE sport (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    min_roster INTEGER NOT NULL,          -- a team needs this many players to be approved
    max_roster INTEGER NOT NULL
);

-- status: open (taking teams) -> closed (registration over) -> published (bracket out) -> finished
CREATE TABLE tournament (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sport_id INTEGER NOT NULL REFERENCES sport(id),
    name TEXT NOT NULL,
    location TEXT,
    description TEXT,
    bracket_size INTEGER NOT NULL CHECK (bracket_size IN (4, 8)),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed', 'published', 'finished')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Which users run which tournaments (admins assign these)
CREATE TABLE tournament_organizer (
    tournament_id INTEGER NOT NULL REFERENCES tournament(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES user(id),
    PRIMARY KEY (tournament_id, user_id)
);

-- The person who registers a team is its captain.
CREATE TABLE team (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tournament_id INTEGER NOT NULL REFERENCES tournament(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    captain_user_id INTEGER NOT NULL REFERENCES user(id),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    seed INTEGER,                         -- set when the organizer publishes the bracket
    invite_code TEXT NOT NULL UNIQUE,     -- the secret part of the invite link
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (tournament_id, name)
);

-- Who plays on which team. tournament_id is copied here so the database itself
-- stops someone from joining two teams in the same tournament.
CREATE TABLE team_member (
    team_id INTEGER NOT NULL REFERENCES team(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES user(id),
    tournament_id INTEGER NOT NULL REFERENCES tournament(id) ON DELETE CASCADE,
    joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (team_id, user_id),
    UNIQUE (tournament_id, user_id)
);

-- One row per bracket match ("match" is a SQL keyword, so the table is "game").
-- round 1 is the first round. slot is the position inside the round, starting at 0.
-- The winner of (round, slot) goes to (round + 1, slot / 2): team1 if slot is even, team2 if odd.
CREATE TABLE game (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tournament_id INTEGER NOT NULL REFERENCES tournament(id) ON DELETE CASCADE,
    round INTEGER NOT NULL,
    slot INTEGER NOT NULL,
    team1_id INTEGER REFERENCES team(id),
    team2_id INTEGER REFERENCES team(id),
    score1 INTEGER,
    score2 INTEGER,
    winner_id INTEGER REFERENCES team(id),
    is_bye INTEGER NOT NULL DEFAULT 0,    -- one team had no opponent and moved on automatically
    start_time TEXT,
    location TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (tournament_id, round, slot)
);

CREATE INDEX team_tournament_idx ON team(tournament_id);
CREATE INDEX member_user_idx ON team_member(user_id);
CREATE INDEX game_tournament_idx ON game(tournament_id);
