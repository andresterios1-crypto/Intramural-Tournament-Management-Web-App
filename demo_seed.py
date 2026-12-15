"""Generate sample data for an empty, migrated demo database."""
import argparse
import hashlib
import os
import secrets
from pathlib import Path

from bracket import build_bracket, next_spot, pick_winner
from security import hash_password
from seed import sql_literal as quote
people = {
    "avery": "Avery Santos", "jordan": "Jordan Park",
    "casey": "Casey Reed", "skyler": "Skyler Chen",
    "cameron": "Cameron Patel", "quinn": "Quinn Brooks", "taylor": "Taylor Kim",
    "reese": "Reese Wilson",
}
DEMO_ADMIN_PASSWORD = "CampusDemo-Admin-47!"

demo_accounts = {
    "captain": "Demo Captain", "captain2": "Morgan Flores",
    "player": "Demo Player", "player2": "Riley Bennett",
}

events = [
    {
        "name": "Demo Volleyball Tournament",
        "sport": "Demo Volleyball",
        "location": "Rec Center Court 1",
        "description": "Open registration for the next intramural volleyball bracket.",
        "status": "open",
        "teams": [
            ("Demo Team", "approved", ["captain", "player"]),
            ("Campus Rec", "pending", ["captain2", "player2"]),
        ],
    },
    {
        "name": "Rec Center Volleyball Cup",
        "sport": "Demo Volleyball",
        "location": "Rec Center Court 1",
        "description": "Four teams closed out the fall volleyball season in a single-elimination cup.",
        "status": "finished",
        "teams": [
            ("Campus Aces", "approved", ["captain", "player", "avery"]),
            ("North Hall Nets", "approved", ["jordan", "captain2", "player2"]),
            ("Sideout Club", "approved", ["casey", "skyler", "cameron"]),
            ("Set Point", "approved", ["quinn", "taylor", "reese"]),
        ],
        "schedule": [
            ("2026-12-05T16:00", "Rec Center Court 1", (25, 19)),
            ("2026-12-05T17:00", "Rec Center Court 2", (23, 25)),
            ("2026-12-07T18:00", "Rec Center Court 1", (26, 24)),
        ],
    },
    {
        "name": "December 3v3 Basketball",
        "sport": "3v3 Basketball",
        "location": "Fieldhouse Court 2",
        "description": "The first semifinal is complete. The remaining teams play Wednesday for a spot in Friday’s final.",
        "status": "published",
        "teams": [
            ("Baseline Crew", "approved", ["captain", "avery", "jordan"]),
            ("Court Runners", "approved", ["captain2", "player", "player2"]),
            ("Arc City", "approved", ["casey", "skyler", "cameron"]),
            ("Fast Break", "approved", ["quinn", "taylor", "reese"]),
        ],
        "schedule": [
            ("2026-12-12T18:00", "Fieldhouse Court 2", (21, 15)),
            ("2026-12-16T19:00", "Fieldhouse Court 2", None),
            ("2026-12-18T19:00", "Fieldhouse Court 2", None),
        ],
    },
    {
        "name": "Winter Futsal Cup",
        "sport": "Indoor Futsal",
        "location": "Recreation Pavilion",
        "description": "January indoor futsal cup. Enter your roster before registration closes on January 8.",
        "status": "open",
        "teams": [
            ("Late Kickoff", "pending", ["captain", "player", "avery", "jordan"]),
            ("South Hall FC", "approved", ["captain2", "player2", "casey", "skyler", "cameron"]),
            ("Rec United", "pending", ["quinn", "taylor", "reese"]),
        ],
    },
]
sports = [("Demo Volleyball", 2, 8), ("3v3 Basketball", 3, 6), ("Indoor Futsal", 5, 9)]


def username(key):
    return key if key in demo_accounts else "demo_roster_" + key


def user_id(key):
    return f"(SELECT id FROM user WHERE username={quote(username(key))})"


def tournament_id(event):
    return f"(SELECT id FROM tournament WHERE name={quote(event['name'])} AND description={quote(event['description'])})"


def winter_events():
    clubs = [
        ("Summit", ["captain", "player", "avery"]),
        ("Harbor", ["captain2", "player2", "jordan"]),
        ("West Hall", ["casey", "skyler", "cameron"]),
        ("East Hall", ["quinn", "taylor", "reese"]),
    ]
    for index, title in enumerate(("Winter Classic", "Residence Cup", "Campus Invitational",
                                   "Courtside Cup", "January Open", "Winter Finals")):
        sport, venue = ("Demo Volleyball", "Rec Center") if index % 2 == 0 else ("3v3 Basketball", "Fieldhouse")
        day = 4 + index * 4
        yield dict(name=title, sport=sport, location=venue, description=f"January intramural series at {venue}.",
                   status="published", teams=[(f"{name} {title}", "approved", members) for name, members in clubs],
                   schedule=[(f"2027-01-{day:02}T18:00", venue + " Court 1", None),
                             (f"2027-01-{day:02}T19:00", venue + " Court 2", None),
                             (f"2027-01-{day+1:02}T19:00", venue + " Court 1", None)])


def render(admin_password):
    sql = [
        "CREATE UNIQUE INDEX demo_single_admin ON user (is_admin) WHERE is_admin=1;",
        "INSERT INTO user (username, name, password_hash, is_admin) VALUES "
        f"('admin', 'Demo Admin', {quote(hash_password(admin_password))}, 1);",
    ]
    for key, name in demo_accounts.items():
        sql.append(f"INSERT INTO user (username, name, password_hash) VALUES "
                   f"({quote(key)}, {quote(name)}, {quote(hash_password('Password'))});")
    for key, name in people.items():
        sql.append(f"INSERT INTO user (username, name, password_hash) VALUES "
                   f"({quote(username(key))}, {quote(name)}, {quote(hash_password(secrets.token_urlsafe(48)))});")
    for name, low, high in sports:
        sql.append(f"INSERT INTO sport (name, min_roster, max_roster) VALUES ({quote(name)}, {low}, {high});")
    return "\n".join(sql) + "\n" + render_events([*events, *winter_events()])


def render_events(fixtures):
    sql = []
    for event in fixtures:
        sport = f"(SELECT id FROM sport WHERE name={quote(event['sport'])})"
        sql.append(f"INSERT INTO tournament (name, sport_id, location, description, status, bracket_size) VALUES "
                   f"({quote(event['name'])}, {sport}, {quote(event['location'])}, {quote(event['description'])}, "
                   f"{quote(event['status'])}, 4);")
        tid = tournament_id(event)
        team_ids = {}
        for seed, (name, status, members) in enumerate(event["teams"], 1):
            code = quote(secrets.token_urlsafe(18))
            seeded = seed if "schedule" in event else None
            sql.append(f"INSERT INTO team (tournament_id, name, captain_user_id, status, seed, invite_code) VALUES "
                       f"({tid}, {quote(name)}, {user_id(members[0])}, {quote(status)}, {quote(seeded)}, {code});")
            team_ids[name] = f"(SELECT id FROM team WHERE invite_code={code})"
            for key in members:
                sql.append(f"INSERT INTO team_member (team_id, user_id, tournament_id) VALUES "
                           f"({team_ids[name]}, {user_id(key)}, {tid});")
        if "Late Kickoff" in team_ids:
            # The captain can issue a fresh link from the team page when ready.
            expired_hash = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
            sql.append(f"INSERT INTO provisional_player (team_id, name, claim_hash, claim_expires_at) VALUES "
                       f"({team_ids['Late Kickoff']}, 'Sam Rivera', {quote(expired_hash)}, '2026-12-12 00:00:00');")
        if "schedule" not in event:
            continue
        games = build_bracket(list(team_ids), 4)
        by_spot = {(game["round"], game["slot"]): game for game in games}
        for game, (time, venue, scores) in zip(games, event["schedule"], strict=True):
            score1, score2 = scores or (None, None)
            if scores:
                winner = pick_winner(game, score1, score2)
                game["winner_id"] = winner
                next_game = next_spot(game["round"], game["slot"], 4)
                if next_game:
                    round_num, slot, side = next_game
                    by_spot[(round_num, slot)][side + "_id"] = winner
            sql.append("INSERT INTO game (tournament_id, round, slot, team1_id, team2_id, winner_id, "
                       "score1, score2, is_bye, start_time, location) VALUES "
                       f"({tid}, {game['round']}, {game['slot']}, {team_ids.get(game['team1_id'], 'NULL')}, "
                       f"{team_ids.get(game['team2_id'], 'NULL')}, {team_ids.get(game['winner_id'], 'NULL')}, "
                       f"{quote(score1)}, {quote(score2)}, {game['is_bye']}, {quote(time)}, {quote(venue)});")
    return "\n".join(sql) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sql_file", type=Path)
    parser.add_argument("--admin-password-file", type=Path)
    args = parser.parse_args()
    password = (args.admin_password_file.read_text().strip() if args.admin_password_file
                else DEMO_ADMIN_PASSWORD)
    if len(password) < 8:
        parser.error("The demo admin password must be at least 8 characters.")
    # Keep the seeded password hashes and team invite codes out of a shared checkout.
    with open(args.sql_file, "x", encoding="utf-8", opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
        output.write(render(password))
