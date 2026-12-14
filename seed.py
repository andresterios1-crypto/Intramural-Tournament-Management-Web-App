"""Makes the database and fills it with demo data. Every demo password is "password".

    python seed.py                       create instance/intramural.db (local)
    python seed.py --reset               delete it and start over
    python seed.py --sql dev/seed.sql    write the demo data as SQL for Cloudflare D1

Demo accounts:
    admin    - admin: manages sports, tournaments and organizers
    tgarcia  - organizer of both tournaments
    alex     - captain of Spike Squad (volleyball) AND a regular player on Golden Boots (soccer)
    sam      - captain of Golden Boots (soccer)
    pat      - on no teams: use them to accept an invite link during the demo
"""
import os
import sqlite3
import sys
from pathlib import Path

from bracket import build_bracket
from db import BASE_DIR, DB_PATH, connect
from security import hash_password

MIGRATIONS = Path(BASE_DIR) / "migrations"

USERS = [  # (username, name, is_admin)
    ("admin", "Admin User", 1),
    ("tgarcia", "Taylor Garcia", 0),
    ("alex", "Alex Rivera", 0),
    ("sam", "Sam Lee", 0),
    ("pat", "Pat Kim", 0),
    ("jordan", "Jordan Patel", 0), ("casey", "Casey Nguyen", 0), ("morgan", "Morgan Brooks", 0),
    ("riley", "Riley Chen", 0), ("jamie", "Jamie Ortiz", 0), ("drew", "Drew Wilson", 0),
    ("quinn", "Quinn Foster", 0), ("avery", "Avery Johnson", 0), ("parker", "Parker Diaz", 0),
    ("reese", "Reese Martin", 0), ("skyler", "Skyler Adams", 0), ("rowan", "Rowan Hughes", 0),
    ("emerson", "Emerson Reyes", 0), ("hayden", "Hayden Clark", 0), ("kai", "Kai Morales", 0),
    ("logan", "Logan Price", 0), ("peyton", "Peyton Ward", 0), ("sage", "Sage Romero", 0),
    ("blake", "Blake Turner", 0), ("dakota", "Dakota Flores", 0), ("finley", "Finley Scott", 0),
    ("harper", "Harper Lopez", 0),
]

SPORTS = [  # (id, name, min_roster, max_roster)
    (1, "Volleyball", 4, 8),
    (2, "Soccer", 5, 12),
]

TOURNAMENTS = [  # (id, sport_id, name, location, description, bracket_size, status)
    (1, 1, "Fall Volleyball Classic", "Rec Center Courts",
     "4-team single elimination. Semifinals Thursday, final Saturday.", 4, "open"),
    (2, 2, "Winter Soccer Cup", "Recreation Field",
     "8-team single elimination. Register your team before the bracket is published!", 8, "open"),
]

TEAMS = [  # (id, tournament_id, name, captain, status, players after the captain)
    (1, 1, "Spike Squad", "alex", "approved", ["jordan", "casey", "morgan"]),
    (2, 1, "Block Party", "riley", "approved", ["jamie", "drew", "quinn"]),
    (3, 1, "Dig Deep", "avery", "approved", ["parker", "reese", "skyler"]),
    (4, 1, "Set Point", "rowan", "approved", ["emerson", "hayden", "kai"]),
    (5, 2, "Golden Boots", "sam", "approved", ["alex", "logan", "peyton", "sage"]),
    (6, 2, "Net Busters", "blake", "approved", ["dakota", "finley", "harper", "jordan"]),
    (7, 2, "Late Kickoff", "casey", "pending", ["riley", "jamie"]),
]

# Volleyball bracket: seed 1 Spike Squad, 2 Set Point, 3 Block Party, 4 Dig Deep
VOLLEYBALL_SEEDS = [1, 4, 2, 3]
VOLLEYBALL_SCHEDULE = {  # (round, slot): (start_time, location)
    (1, 0): ("2026-12-10T18:00", "Rec Center Court 1"),
    (1, 1): ("2026-12-10T19:00", "Rec Center Court 1"),
    (2, 0): ("2026-12-12T17:00", "Rec Center Court 1"),
}


def statements():
    """The demo data as a list of (sql, args)."""
    out = []
    ids = {}
    for user_id, (username, name, is_admin) in enumerate(USERS, start=1):
        ids[username] = user_id
        out.append(("INSERT INTO user (id, username, password_hash, name, is_admin) VALUES (?, ?, ?, ?, ?)",
                    (user_id, username, hash_password("password"), name, is_admin)))
    for sport in SPORTS:
        out.append(("INSERT INTO sport (id, name, min_roster, max_roster) VALUES (?, ?, ?, ?)", sport))
    for t in TOURNAMENTS:
        out.append(("""INSERT INTO tournament (id, sport_id, name, location, description, bracket_size, status)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""", t))
        out.append(("INSERT INTO tournament_organizer (tournament_id, user_id) VALUES (?, ?)", (t[0], ids["tgarcia"])))
    for team_id, tournament_id, name, captain, status, players in TEAMS:
        out.append(("""INSERT INTO team (id, tournament_id, name, captain_user_id, status, invite_code)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (team_id, tournament_id, name, ids[captain], status, f"demo-invite-{team_id}")))
        for username in [captain] + players:
            out.append(("INSERT INTO team_member (team_id, user_id, tournament_id) VALUES (?, ?, ?)",
                        (team_id, ids[username], tournament_id)))

    # publish the volleyball bracket, so the demo can start at the semifinals
    for game in build_bracket(VOLLEYBALL_SEEDS, 4):
        start_time, location = VOLLEYBALL_SCHEDULE.get((game["round"], game["slot"]), (None, None))
        out.append(("""INSERT INTO game (tournament_id, round, slot, team1_id, team2_id, winner_id, is_bye,
                                         start_time, location) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (game["round"], game["slot"], game["team1_id"], game["team2_id"], game["winner_id"],
                     game["is_bye"], start_time, location)))
    for seed, team_id in enumerate(VOLLEYBALL_SEEDS, start=1):
        out.append(("UPDATE team SET seed=? WHERE id=?", (seed, team_id)))
    out.append(("UPDATE tournament SET status='published' WHERE id=1", ()))
    return out


def create_local(path, reset):
    if os.path.exists(path):
        if not reset:
            sys.exit(f"{path} already exists. Run with --reset to delete it and start over.")
        os.remove(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = connect(path)
    for migration in sorted(MIGRATIONS.glob("*.sql")):
        conn.executescript(migration.read_text())
    with conn:
        for sql, args in statements():
            conn.execute(sql, args)
    conn.close()
    print(f"Created {path} with demo data. Every demo password is 'password'.")


def sql_literal(value):
    if value is None:
        return "NULL"
    if isinstance(value, int):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def write_sql(path):
    lines = []
    for sql, args in statements():
        for arg in args:
            sql = sql.replace("?", sql_literal(arg), 1)
        lines.append(" ".join(sql.split()) + ";")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as f:
        f.write("-- Demo data for an EMPTY database. Every password is 'password'.\n")
        f.write("\n".join(lines) + "\n")
    print(f"Wrote {path}")


if __name__ == "__main__":
    if "--sql" in sys.argv:
        write_sql(sys.argv[sys.argv.index("--sql") + 1])
    else:
        create_local(DB_PATH, "--reset" in sys.argv)
