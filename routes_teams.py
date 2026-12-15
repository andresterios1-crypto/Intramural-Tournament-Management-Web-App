"""Routes for players and captains: browse tournaments, register a team,
invite teammates, see rosters, games and brackets."""
import secrets

from flask import Blueprint, g, request

import db
from bracket import round_name
from db import query
from permissions import captain_view, is_captain, is_member, login_required
from security import USERNAME, new_claim_link

teams_bp = Blueprint("teams", __name__)

LOCKED = ("published", "finished")  # rosters can't change once the bracket is out


# ---------------- shared helpers (the competition routes use these too) ----------------

def get_tournament(tournament_id):
    return query("""SELECT t.*, s.name AS sport, s.min_roster, s.max_roster
                    FROM tournament t JOIN sport s ON s.id = t.sport_id WHERE t.id=?""",
                 tournament_id, one=True)


def get_team(team_id):
    return query("SELECT * FROM team WHERE id=?", team_id, one=True)


def game_rows(where, *args, include_result_token=False):
    """Games with team names filled in, plus the round name ("Semifinals")."""
    token = ", gm.result_token" if include_result_token else ""
    rows = query(f"""SELECT gm.id, gm.round, gm.slot, gm.team1_id, gm.team2_id, gm.winner_id,
                            gm.score1, gm.score2, gm.is_bye, gm.start_time, gm.location, gm.updated_at
                            {token}, t1.name AS team1, t2.name AS team2, tr.bracket_size,
                            tr.name AS tournament, tr.id AS tournament_id
                     FROM game gm
                     JOIN tournament tr ON tr.id = gm.tournament_id
                     LEFT JOIN team t1 ON t1.id = gm.team1_id
                     LEFT JOIN team t2 ON t2.id = gm.team2_id
                     WHERE {where}
                     ORDER BY gm.round, gm.slot""", *args)
    for row in rows:
        row["round_name"] = round_name(row["round"], row["bracket_size"])
    return rows


def bracket_view(tournament_id):
    tournament = get_tournament(tournament_id)
    games = game_rows("gm.tournament_id=?", tournament_id)
    rounds = []
    for game in games:
        if not rounds or rounds[-1]["round"] != game["round"]:
            rounds.append({"round": game["round"], "name": game["round_name"], "games": []})
        rounds[-1]["games"].append(game)
    champion = None
    if rounds and rounds[-1]["games"][0]["winner_id"]:
        final = rounds[-1]["games"][0]
        champion = final["team1"] if final["winner_id"] == final["team1_id"] else final["team2"]
    return {"status": tournament["status"], "rounds": rounds, "champion": champion}


def roster_of(team_id):
    return query("""SELECT u.id, u.name, u.username, u.is_disabled, (u.id = t.captain_user_id) AS is_captain,
                           0 AS provisional, m.joined_at AS joined_at
                    FROM team_member m JOIN user u ON u.id = m.user_id JOIN team t ON t.id = m.team_id
                    WHERE m.team_id=?
                    UNION ALL
                    SELECT id, name, NULL, 0, 0, 1, NULL FROM provisional_player WHERE team_id=?
                    ORDER BY provisional, is_captain DESC, joined_at, id""", team_id, team_id)


# ---------------- browse ----------------

@teams_bp.get("/api/sports")
@login_required
def sports():
    return query("SELECT * FROM sport ORDER BY name")


@teams_bp.get("/api/tournaments")
@login_required
def tournaments():
    if captain_view():
        return {"error": "Use My Teams to view your schedule"}, 403
    sql = """SELECT t.id, t.name, t.location, t.status, t.bracket_size, s.name AS sport, s.id AS sport_id,
                    (SELECT COUNT(*) FROM team WHERE tournament_id=t.id AND status='approved') AS approved_teams,
                    (SELECT m.team_id FROM team_member m WHERE m.tournament_id=t.id AND m.user_id=?) AS my_team_id
             FROM tournament t JOIN sport s ON s.id = t.sport_id"""
    args = [g.user["id"]]
    sport_id = request.args.get("sport_id", type=int)
    if sport_id:
        sql += " WHERE s.id=?"
        args.append(sport_id)
    rows = query(sql + " ORDER BY t.id DESC", *args)
    if g.user["is_admin"]:
        by_id = {row["id"]: row for row in rows}
        for row in rows:
            row["games"] = []
        where = "tr.status='published' AND gm.is_bye=0 AND gm.team1_id IS NOT NULL AND gm.team2_id IS NOT NULL"
        if sport_id:
            where += " AND tr.sport_id=?"
        for game in game_rows(where, *([sport_id] if sport_id else []), include_result_token=True):
            if game["tournament_id"] in by_id:
                by_id[game["tournament_id"]]["games"].append(game)
    return rows


@teams_bp.get("/api/tournaments/<int:tournament_id>")
@login_required
def tournament_detail(tournament_id):
    if captain_view():
        return {"error": "Use My Teams to view your schedule"}, 403
    tournament = get_tournament(tournament_id)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    my_team = query("""SELECT t.id, t.name, t.status FROM team t JOIN team_member m ON m.team_id=t.id
                       WHERE t.tournament_id=? AND m.user_id=?""", tournament_id, g.user["id"], one=True)
    teams = query("""SELECT t.id, t.name, t.seed, u.name AS captain,
                            (SELECT COUNT(*) FROM team_roster_slot WHERE team_id=t.id) AS players
                     FROM team t JOIN user u ON u.id = t.captain_user_id
                     WHERE t.tournament_id=? AND t.status='approved'
                     ORDER BY t.seed IS NULL, t.seed, t.name""", tournament_id)
    return {**tournament, "teams": teams, "my_team": my_team}


# the bracket page asks for this every few seconds so new results show up by themselves
@teams_bp.get("/api/tournaments/<int:tournament_id>/bracket")
@login_required
def bracket(tournament_id):
    if captain_view():
        return {"error": "Use My Teams to view your schedule"}, 403
    if get_tournament(tournament_id) is None:
        return {"error": "Tournament not found"}, 404
    return bracket_view(tournament_id)


# ---------------- register a team (you become captain) ----------------

@teams_bp.post("/api/tournaments/<int:tournament_id>/teams")
@login_required
def register_team(tournament_id):
    tournament = get_tournament(tournament_id)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    if tournament["status"] != "open":
        return {"error": "Registration is closed"}, 400
    name = str((request.get_json(silent=True) or {}).get("name", "")).strip()
    if not name or len(name) > 40:
        return {"error": "Team name must be 1-40 characters"}, 400

    code = secrets.token_urlsafe(8)
    try:
        # Both inserts happen together: the team, and its captain on the roster.
        # The database refuses if you're already on a team in this tournament.
        changed = db.batch([
            ("""INSERT INTO team (tournament_id, name, captain_user_id, invite_code)
                SELECT ?, ?, ?, ? WHERE EXISTS (SELECT 1 FROM tournament WHERE id=? AND status='open')""",
             (tournament_id, name, g.user["id"], code, tournament_id)),
            ("""INSERT INTO team_member (team_id, user_id, tournament_id)
                SELECT id, ?, tournament_id FROM team WHERE invite_code=?""",
             (g.user["id"], code)),
        ])
    except db.IntegrityError as exc:
        if "team_member" in str(exc):
            return {"error": "You're already on a team in this tournament"}, 400
        return {"error": "That team name is taken in this tournament"}, 400
    if not changed[0]:
        return {"error": "Registration is closed"}, 400
    team = query("SELECT id FROM team WHERE invite_code=?", code, one=True)
    return {"id": team["id"]}, 201


# ---------------- team page (players and captains share it) ----------------

@teams_bp.get("/api/teams/<int:team_id>")
@login_required
def team_page(team_id):
    team = get_team(team_id)
    if team is None:
        return {"error": "Team not found"}, 404
    tournament = get_tournament(team["tournament_id"])
    captain = is_captain(team)
    member = is_member(team_id)
    roster_visible = member or bool(g.user["is_admin"])
    if not captain and captain_view():
        return {"error": "Team not found"}, 404
    if not roster_visible and team["status"] != "approved":
        return {"error": "Team not found"}, 404
    roster = roster_of(team_id)
    members = [{key: row[key] for key in ("id", "name", "username", "is_captain", "is_disabled")}
               for row in roster if not row["provisional"]]
    provisional = [{"id": row["id"], "name": row["name"]} for row in roster if row["provisional"]]
    reports = query("SELECT game_id, score1, score2 FROM score_report WHERE team_id=?",
                    team_id) if captain else []
    return {
        "id": team["id"],
        "name": team["name"],
        "status": team["status"],
        "seed": team["seed"],
        "tournament": {"id": tournament["id"], "name": tournament["name"], "sport": tournament["sport"],
                       "status": tournament["status"], "min_roster": tournament["min_roster"],
                       "max_roster": tournament["max_roster"]},
        "members": members if roster_visible else [],
        "roster_visible": roster_visible,
        "roster_size": len(members) + len(provisional),
        "provisional_count": len(provisional) if roster_visible else 0,
        "provisional_players": provisional if captain or g.user["is_admin"] else [],
        "games": game_rows("(gm.team1_id=? OR gm.team2_id=?) AND gm.is_bye=0" +
                           (" AND gm.winner_id IS NULL" if captain and not g.user["is_admin"] else ""), team_id, team_id),
        # the page uses these to decide which buttons to show; the routes below check again
        "is_captain": captain,
        "is_member": member,
        "score_reports": reports,
        "roster_locked": tournament["status"] in LOCKED,
        # only the captain gets the invite code
        "invite_code": team["invite_code"] if captain else None,
    }


# captain removes a player, or a player leaves the team themselves
@teams_bp.delete("/api/teams/<int:team_id>/members/<int:user_id>")
@login_required
def remove_member(team_id, user_id):
    team = get_team(team_id)
    if team is None:
        return {"error": "Team not found"}, 404
    leaving_self = user_id == g.user["id"]
    if not (is_captain(team) or leaving_self):
        return {"error": "Only the captain can remove players"}, 403
    if user_id == team["captain_user_id"]:
        return {"error": "The captain can't leave the team"}, 400
    if get_tournament(team["tournament_id"])["status"] in LOCKED:
        return {"error": "Rosters are locked once the bracket is published"}, 400
    result = query("""DELETE FROM team_member WHERE team_id=? AND user_id=? AND EXISTS (
                          SELECT 1 FROM team t JOIN tournament tr ON tr.id=t.tournament_id
                          WHERE t.id=? AND t.captain_user_id!=? AND (t.captain_user_id=? OR ?=?)
                            AND tr.status IN ('open', 'closed')
                      )""", team_id, user_id, team_id, user_id, g.user["id"], user_id, g.user["id"], write=True)
    if not result["changes"]:
        return {"error": "That player isn't on this team"}, 404
    return {"ok": True}


# captain makes a new invite link (the old one stops working)
@teams_bp.post("/api/teams/<int:team_id>/invite/reset")
@login_required
def reset_invite(team_id):
    team = get_team(team_id)
    if not is_captain(team):
        return {"error": "Only the captain can do that"}, 403
    code = secrets.token_urlsafe(8)
    result = query("UPDATE team SET invite_code=? WHERE id=? AND captain_user_id=?",
                   code, team_id, g.user["id"], write=True)
    if not result["changes"]:
        return {"error": "Only the captain can do that"}, 403
    return {"invite_code": code}


# ---------------- invites ----------------

def provisional_roster_error(team):
    if team["status"] == "rejected":
        return {"error": "This team was not accepted into the tournament"}, 400
    if get_tournament(team["tournament_id"])["status"] in LOCKED:
        return {"error": "Rosters are locked once the bracket is published"}, 400
    return None


@teams_bp.post("/api/teams/<int:team_id>/provisional")
@login_required
def add_provisional_player(team_id):
    team = get_team(team_id)
    if not is_captain(team):
        return {"error": "Only the captain can add provisional players"}, 403
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return {"error": "Enter the player's details"}, 400
    name = str(data.get("name") or "").strip()
    username = str(data.get("username") or "").strip()
    if not name or len(name) > 60:
        return {"error": "Enter the player's name (up to 60 characters)"}, 400
    if username and not USERNAME.fullmatch(username):
        return {"error": "Username must be 3-30 letters, numbers or _"}, 400

    code, digest, expires_at = new_claim_link()
    result = query("""INSERT INTO provisional_player (team_id, name, suggested_username, claim_hash, claim_expires_at)
                      SELECT t.id, ?, ?, ?, ? FROM team t
                      JOIN tournament tr ON tr.id=t.tournament_id JOIN sport s ON s.id=tr.sport_id
                      WHERE t.id=? AND t.captain_user_id=? AND t.status!='rejected' AND tr.status IN ('open', 'closed')
                        AND (SELECT COUNT(*) FROM team_roster_slot WHERE team_id=t.id) < s.max_roster""",
                   name, username, digest, expires_at, team_id, g.user["id"], write=True)
    if not result["changes"]:
        return provisional_roster_error(get_team(team_id) or team) or ({"error": "This team's roster is full"}, 400)
    return {"id": result["last_id"], "claim_code": code}, 201


@teams_bp.post("/api/teams/<int:team_id>/provisional/<int:player_id>/link")
@login_required
def replace_claim_link(team_id, player_id):
    if not is_captain(get_team(team_id)):
        return {"error": "Only the captain can issue claim links"}, 403
    code, digest, expires_at = new_claim_link()
    result = query("""UPDATE provisional_player SET claim_hash=?, claim_expires_at=?
                      WHERE id=? AND team_id=? AND EXISTS (
                          SELECT 1 FROM team WHERE id=? AND captain_user_id=? AND status!='rejected'
                      )""", digest, expires_at, player_id, team_id, team_id, g.user["id"], write=True)
    if not result["changes"]:
        return {"error": "This provisional player is no longer available"}, 404
    return {"claim_code": code}


@teams_bp.delete("/api/teams/<int:team_id>/provisional/<int:player_id>")
@login_required
def remove_provisional_player(team_id, player_id):
    team = get_team(team_id)
    if not is_captain(team):
        return {"error": "Only the captain can remove provisional players"}, 403
    result = query("""DELETE FROM provisional_player WHERE id=? AND team_id=? AND EXISTS (
                          SELECT 1 FROM team t JOIN tournament tr ON tr.id=t.tournament_id
                          WHERE t.id=? AND t.captain_user_id=? AND tr.status IN ('open', 'closed')
                      )""", player_id, team_id, team_id, g.user["id"], write=True)
    if not result["changes"]:
        return provisional_roster_error(get_team(team_id) or team) or (
            {"error": "This provisional player is no longer on the roster"}, 404)
    return {"ok": True}


@teams_bp.get("/api/invites/<code>")
@login_required
def invite_preview(code):
    team = query("""SELECT t.id, t.name, t.status, tr.id AS tournament_id, tr.name AS tournament, tr.status AS tournament_status,
                           s.name AS sport, s.max_roster, u.name AS captain,
                           (SELECT COUNT(*) FROM team_roster_slot WHERE team_id=t.id) AS players
                    FROM team t JOIN tournament tr ON tr.id=t.tournament_id JOIN sport s ON s.id=tr.sport_id
                    JOIN user u ON u.id=t.captain_user_id WHERE t.invite_code=?""", code, one=True)
    if team is None:
        return {"error": "This invite link isn't valid anymore. Ask your captain for a new one"}, 404
    team["already_member"] = is_member(team["id"])
    team["accept_error"] = None
    if not team["already_member"]:
        if team["status"] == "rejected":
            team["accept_error"] = "This team was not accepted into the tournament"
        elif team["tournament_status"] in LOCKED:
            team["accept_error"] = "Rosters are locked once the bracket is published"
        elif query("SELECT 1 FROM team_member WHERE tournament_id=? AND user_id=?",
                   team["tournament_id"], g.user["id"], one=True):
            team["accept_error"] = "You're already on another team in this tournament"
        elif team["players"] >= team["max_roster"]:
            team["accept_error"] = "This team's roster is full"
    return team


@teams_bp.post("/api/invites/<code>/accept")
@login_required
def accept_invite(code):
    team = query("SELECT * FROM team WHERE invite_code=?", code, one=True)
    if team is None:
        return {"error": "This invite link isn't valid anymore"}, 404
    try:
        # One statement checks everything at once, so two people accepting the last
        # roster spot at the same moment can't both get in.
        result = query("""INSERT INTO team_member (team_id, user_id, tournament_id)
                          SELECT t.id, ?, t.tournament_id FROM team t
                          JOIN tournament tr ON tr.id = t.tournament_id
                          JOIN sport s ON s.id = tr.sport_id
                          WHERE t.id=? AND t.invite_code=? AND t.status != 'rejected' AND tr.status IN ('open', 'closed')
                            AND (SELECT COUNT(*) FROM team_roster_slot WHERE team_id=t.id) < s.max_roster""",
                       g.user["id"], team["id"], code, write=True)
    except db.IntegrityError:
        if is_member(team["id"]):
            return {"error": "You're already on this team"}, 400
        return {"error": "You're already on another team in this tournament"}, 400
    if not result["changes"]:
        team = query("SELECT * FROM team WHERE invite_code=?", code, one=True)
        if team is None:
            return {"error": "This invite link isn't valid anymore"}, 404
        tournament = get_tournament(team["tournament_id"])
        if team["status"] == "rejected":
            return {"error": "This team was not accepted into the tournament"}, 400
        if tournament["status"] in LOCKED:
            return {"error": "Rosters are locked once the bracket is published"}, 400
        return {"error": "This team's roster is full"}, 400
    return {"team_id": team["id"]}


# ---------------- my stuff ----------------

@teams_bp.get("/api/my/teams")
@login_required
def my_teams():
    return query("""SELECT t.id, t.name, t.status, tr.id AS tournament_id, tr.name AS tournament,
                           tr.status AS tournament_status, s.name AS sport,
                           (t.captain_user_id = ?) AS is_captain,
                           (SELECT COUNT(*) FROM team_roster_slot WHERE team_id=t.id) AS players
                    FROM team_member m JOIN team t ON t.id=m.team_id
                    JOIN tournament tr ON tr.id=t.tournament_id JOIN sport s ON s.id=tr.sport_id
                    WHERE m.user_id=? AND (?=0 OR t.captain_user_id=m.user_id) ORDER BY t.id DESC""",
                 g.user["id"], g.user["id"], int(captain_view()))


@teams_bp.get("/api/my/games")
@login_required
def my_games():
    if captain_view():
        return sorted(game_rows("""gm.is_bye=0 AND gm.winner_id IS NULL AND EXISTS (SELECT 1 FROM team t
            WHERE t.captain_user_id=? AND t.id IN (gm.team1_id, gm.team2_id))""", g.user["id"]),
            key=lambda game: game["start_time"] or "9999")
    games = game_rows("""gm.is_bye=0 AND EXISTS (SELECT 1 FROM team_member m WHERE m.user_id=?
                         AND (m.team_id = gm.team1_id OR m.team_id = gm.team2_id))""", g.user["id"])
    # games without a result first, soonest first
    games.sort(key=lambda gm: (gm["winner_id"] is not None, gm["start_time"] or "9999"))
    return games
