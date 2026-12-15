"""Tournament administration and captain score reports."""
import secrets

from flask import Blueprint, g, request

import db
from bracket import BracketError, build_bracket, check_clear, check_score_change, next_spot, pick_winner
from db import query
from permissions import admin_required, is_captain, login_required
from routes_teams import LOCKED, bracket_view, game_rows, get_team, get_tournament

competition_bp = Blueprint("competition", __name__, url_prefix="/api/admin")
score_reports_bp = Blueprint("score_reports", __name__)


# everything the manage page needs in one call
@competition_bp.get("/tournaments/<int:tournament_id>/competition")
@admin_required
def manage(tournament_id):
    tournament = get_tournament(tournament_id)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    teams = query("""SELECT t.id, t.name, t.status, t.seed, u.name AS captain,
                            (SELECT COUNT(*) FROM team_roster_slot WHERE team_id=t.id) AS players
                     FROM team t JOIN user u ON u.id=t.captain_user_id
                     WHERE t.tournament_id=? ORDER BY t.seed IS NULL, t.seed, t.created_at""", tournament_id)
    reports = query("""SELECT sr.game_id, sr.team_id, t.name AS team, u.name AS reporter,
                              sr.score1, sr.score2, sr.revision
                       FROM score_report sr JOIN game gm ON gm.id=sr.game_id
                       JOIN team t ON t.id=sr.team_id JOIN user u ON u.id=sr.reporter_user_id
                       WHERE gm.tournament_id=? ORDER BY sr.team_id""", tournament_id)
    by_game = {}
    for report in reports:
        by_game.setdefault(report["game_id"], []).append(report)
    games = game_rows("gm.tournament_id=?", tournament_id, include_result_token=True)
    for game in games:
        game["reports"] = by_game.get(game["id"], [])
    return {**tournament, "teams": teams, "games": games,
            "bracket": bracket_view(tournament_id)}


# ---------------- registrations ----------------

@competition_bp.post("/teams/<int:team_id>/status")
@admin_required
def set_team_status(team_id):
    team = get_team(team_id)
    if team is None:
        return {"error": "Team not found"}, 404
    tournament = get_tournament(team["tournament_id"])
    if tournament["status"] in LOCKED:
        return {"error": "The bracket is already published"}, 400

    status = (request.get_json(silent=True) or {}).get("status")
    if status not in ("pending", "approved", "rejected"):
        return {"error": "Status must be pending, approved or rejected"}, 400
    if status == "approved":
        players = query("SELECT COUNT(*) AS n FROM team_roster_slot WHERE team_id=?", team_id, one=True)["n"]
        if players < tournament["min_roster"]:
            return {"error": f"{team['name']} needs at least {tournament['min_roster']} players "
                             f"({players} so far)"}, 400
        approved = query("SELECT COUNT(*) AS n FROM team WHERE tournament_id=? AND status='approved' AND id!=?",
                         tournament["id"], team_id, one=True)["n"]
        if approved >= tournament["bracket_size"]:
            return {"error": f"The bracket only holds {tournament['bracket_size']} teams"}, 400
    query("UPDATE team SET status=? WHERE id=?", status, team_id, write=True)
    return {"ok": True}


# close registration (no new teams) or open it again
@competition_bp.post("/tournaments/<int:tournament_id>/registration")
@admin_required
def set_registration(tournament_id):
    tournament = get_tournament(tournament_id)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    if tournament["status"] in LOCKED:
        return {"error": "The bracket is already published"}, 400
    status = "open" if (request.get_json(silent=True) or {}).get("open") else "closed"
    query("UPDATE tournament SET status=? WHERE id=?", status, tournament_id, write=True)
    return {"ok": True}


# ---------------- bracket ----------------

@competition_bp.post("/tournaments/<int:tournament_id>/publish")
@admin_required
def publish(tournament_id):
    """Body: {"team_ids": [seed 1 team id, seed 2 team id, ...]}"""
    tournament = get_tournament(tournament_id)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    if tournament["status"] in LOCKED:
        return {"error": "The bracket is already published"}, 400

    team_ids = (request.get_json(silent=True) or {}).get("team_ids") or []
    approved = {t["id"] for t in query("SELECT id FROM team WHERE tournament_id=? AND status='approved'",
                                       tournament_id)}
    if len(team_ids) != len(set(team_ids)) or set(team_ids) != approved:
        return {"error": "Seed every approved team exactly once"}, 400
    try:
        games = build_bracket(team_ids, tournament["bracket_size"])
    except BracketError as exc:
        return {"error": str(exc)}, 400

    # one transaction: create all games, save seeds, mark the tournament published
    statements = [("""INSERT INTO game (tournament_id, round, slot, team1_id, team2_id, winner_id, is_bye)
                      VALUES (?, ?, ?, ?, ?, ?, ?)""",
                   (tournament_id, gm["round"], gm["slot"], gm["team1_id"], gm["team2_id"],
                    gm["winner_id"], gm["is_bye"])) for gm in games]
    statements += [("UPDATE team SET seed=? WHERE id=?", (seed, team_id))
                   for seed, team_id in enumerate(team_ids, start=1)]
    statements.append(("UPDATE tournament SET status='published' WHERE id=?", (tournament_id,)))
    try:
        db.batch(statements)
    except db.IntegrityError:
        return {"error": "The bracket changed. Reload the tournament and try again."}, 409
    return {"ok": True}


# undo publishing, only allowed before any real game has a result
@competition_bp.post("/tournaments/<int:tournament_id>/unpublish")
@admin_required
def unpublish(tournament_id):
    tournament = get_tournament(tournament_id)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    if tournament["status"] != "published":
        return {"error": "The bracket isn't published"}, 400
    if query("SELECT 1 FROM game WHERE tournament_id=? AND is_bye=0 AND winner_id IS NOT NULL",
             tournament_id, one=True):
        return {"error": "Games already have results. Clear them first"}, 400
    changed = db.batch([
        ("""UPDATE tournament SET status='closed' WHERE id=? AND status='published' AND NOT EXISTS (
                SELECT 1 FROM game WHERE tournament_id=? AND is_bye=0 AND winner_id IS NOT NULL
            )""", (tournament_id, tournament_id)),
        ("""DELETE FROM game WHERE tournament_id=? AND EXISTS (
                SELECT 1 FROM tournament WHERE id=? AND status='closed'
            )""", (tournament_id, tournament_id)),
        ("""UPDATE team SET seed=NULL WHERE tournament_id=? AND EXISTS (
                SELECT 1 FROM tournament WHERE id=? AND status='closed'
            )""", (tournament_id, tournament_id)),
    ])
    if not changed[0]:
        return {"error": "The bracket changed. Reload the tournament and try again."}, 409
    return {"ok": True}


# ---------------- games ----------------

def load_game(game_id):
    """Returns (game, tournament, next_game) or an error response."""
    game = query("SELECT * FROM game WHERE id=?", game_id, one=True)
    if game is None:
        return None, None, None
    tournament = get_tournament(game["tournament_id"])
    spot = next_spot(game["round"], game["slot"], tournament["bracket_size"])
    next_game = None
    if spot:
        next_game = query("SELECT * FROM game WHERE tournament_id=? AND round=? AND slot=?",
                          game["tournament_id"], spot[0], spot[1], one=True)
    return game, tournament, next_game


@competition_bp.put("/games/<int:game_id>")
@admin_required
def schedule_game(game_id):
    game, tournament, _ = load_game(game_id)
    if game is None:
        return {"error": "Game not found"}, 404
    data = request.get_json(silent=True) or {}
    start_time = str(data.get("start_time") or "")[:16] or None   # "2026-12-10T18:30"
    location = str(data.get("location") or "").strip()[:60] or None
    query("UPDATE game SET start_time=?, location=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
          start_time, location, game_id, write=True)
    return {"ok": True}


STALE_GAME = "This game changed. Reload it and try again."


def result_writer(game, tournament, next_game, scores, winner, *, report=None):
    # Gate the follow-up writes on a token unique to this update. A competing
    # result, changed lineup, or revised report leaves the entire bracket intact.
    token = secrets.token_hex(16)
    change_winner = winner != game["winner_id"]
    sql = """UPDATE game SET score1=?, score2=?, winner_id=?, result_token=?, updated_at=CURRENT_TIMESTAMP
             WHERE id=? AND team1_id IS ? AND team2_id IS ? AND result_token IS ?
               AND EXISTS (SELECT 1 FROM tournament WHERE id=? AND status IN ('published', 'finished'))"""
    args = (*scores, winner, token, game["id"], game["team1_id"], game["team2_id"],
            game["result_token"], tournament["id"])
    if change_winner and next_game:
        sql += " AND EXISTS (SELECT 1 FROM game WHERE id=? AND winner_id IS NULL)"
        args += (next_game["id"],)
    if report:
        sql += " AND EXISTS (SELECT 1 FROM score_report WHERE game_id=? AND team_id=? AND revision=?)"
        args += (game["id"], report["team_id"], report["revision"])
    statements = [(sql, args)]
    spot = next_spot(game["round"], game["slot"], tournament["bracket_size"])
    if spot and next_game is None:
        return {"error": STALE_GAME}, 409
    if spot and change_winner:
        side = spot[2] + "_id"
        statements.append((f"""UPDATE game SET {side}=?, score1=NULL, score2=NULL, result_token=?, updated_at=CURRENT_TIMESTAMP
                              WHERE id=? AND EXISTS (SELECT 1 FROM game WHERE id=? AND result_token=?)""",
                           (winner, token, next_game["id"], game["id"], token)))
    if not spot:
        statements.append(("""UPDATE tournament SET status=? WHERE id=? AND EXISTS (
                                  SELECT 1 FROM game WHERE id=? AND result_token=?
                              )""", ("published" if winner is None else "finished", tournament["id"],
                                     game["id"], token)))
    if not db.batch(statements)[0]:
        return {"error": STALE_GAME}, 409
    return {"ok": True, "winner_id": winner}


def score_values(data):
    scores = data.get("score1"), data.get("score2")
    if any(type(score) is not int or not 0 <= score <= 9999 for score in scores):
        raise BracketError("Scores must be whole numbers from 0 to 9999")
    return scores


def view_is_current(game, data):
    return all(key not in data or game[key] == data[key]
               for key in ("team1_id", "team2_id", "result_token"))


@competition_bp.post("/games/<int:game_id>/start", defaults={"starting": True})
@competition_bp.post("/games/<int:game_id>/point", defaults={"starting": False})
@admin_required
def add_point(game_id, starting):
    game, tournament, _ = load_game(game_id)
    if game is None:
        return {"error": "Game not found"}, 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or (not starting and data.get("side") not in ("score1", "score2")):
        return {"error": "Choose a team"}, 400
    if (not view_is_current(game, data) or tournament["status"] != "published"
            or game["winner_id"] or game["is_bye"] or not all((game["team1_id"], game["team2_id"]))):
        return {"error": STALE_GAME}, 409
    scores = [game["score1"] or 0, game["score2"] or 0]
    if starting:
        if game["score1"] is not None:
            return {"error": "Game already started"}, 409
    else:
        delta = data.get("delta", 1)
        if type(delta) is not int or delta not in (-1, 1):
            return {"error": "Adjust one point at a time"}, 400
        scores[0 if data["side"] == "score1" else 1] += delta
        if min(scores) < 0:
            return {"error": "Score cannot be negative"}, 400
    if max(scores) > 9999:
        return {"error": "Maximum score reached"}, 400
    changed = query("""UPDATE game SET score1=?, score2=?, result_token=?, updated_at=CURRENT_TIMESTAMP
                       WHERE id=? AND result_token IS ? AND winner_id IS NULL""",
                    *scores, secrets.token_hex(16), game_id, game["result_token"], write=True)
    if not changed["changes"]:
        return {"error": STALE_GAME}, 409
    return {"ok": True}


@competition_bp.put("/games/<int:game_id>/score")
@admin_required
def record_score(game_id):
    game, tournament, next_game = load_game(game_id)
    if game is None:
        return {"error": "Game not found"}, 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "Enter both scores"}, 400
    if not view_is_current(game, data):
        return {"error": STALE_GAME}, 409
    try:
        scores = score_values(data)
        winner = pick_winner(game, *scores)
        check_score_change(game, next_game, winner)
    except BracketError as exc:
        return {"error": str(exc)}, 400
    return result_writer(game, tournament, next_game, scores, winner)


@competition_bp.delete("/games/<int:game_id>/score")
@admin_required
def clear_score(game_id):
    game, tournament, next_game = load_game(game_id)
    if game is None:
        return {"error": "Game not found"}, 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not view_is_current(game, data):
        return {"error": STALE_GAME}, 409
    try:
        check_clear(game, next_game)
    except BracketError as exc:
        return {"error": str(exc)}, 400
    return result_writer(game, tournament, next_game, (None, None), None)


@competition_bp.post("/games/<int:game_id>/reports/<int:team_id>/confirm")
@admin_required
def confirm_report(game_id, team_id):
    game, tournament, next_game = load_game(game_id)
    if game is None:
        return {"error": "Game not found"}, 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or game["winner_id"] is not None:
        return {"error": STALE_GAME}, 409
    report = query("""SELECT team_id, revision, score1, score2 FROM score_report
                      WHERE game_id=? AND team_id=? AND revision=?""",
                   game_id, team_id, str(data.get("revision", "")), one=True)
    if report is None:
        return {"error": "This report changed. Reload the game and review the updated report."}, 409
    try:
        scores = report["score1"], report["score2"]
        winner = pick_winner(game, *scores)
        check_score_change(game, next_game, winner)
    except BracketError as exc:
        return {"error": str(exc)}, 400
    return result_writer(game, tournament, next_game, scores, winner, report=report)


@score_reports_bp.put("/api/teams/<int:team_id>/games/<int:game_id>/report")
@login_required
def report_score(team_id, game_id):
    team = get_team(team_id)
    if not is_captain(team):
        return {"error": "Only the captain of this team can report scores"}, 403
    game = query("SELECT * FROM game WHERE id=? AND (team1_id=? OR team2_id=?)",
                 game_id, team_id, team_id, one=True)
    if game is None:
        return {"error": "Game not found for this team"}, 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "Enter both scores"}, 400
    if not view_is_current(game, data):
        return {"error": STALE_GAME}, 409
    try:
        scores = score_values(data)
        pick_winner(game, *scores)
        if game["is_bye"] or game["team1_id"] is None or game["team2_id"] is None:
            raise BracketError("Both teams must be set before reporting a score")
    except BracketError as exc:
        return {"error": str(exc)}, 400
    if game["winner_id"] is not None:
        return {"error": "An official score has already been saved"}, 409

    result = query("""INSERT INTO score_report (game_id, team_id, reporter_user_id, score1, score2, revision)
                      SELECT gm.id, t.id, t.captain_user_id, ?, ?, ? FROM game gm
                      JOIN tournament tr ON tr.id=gm.tournament_id
                      JOIN team t ON t.tournament_id=tr.id
                      WHERE gm.id=? AND t.id=? AND t.captain_user_id=? AND tr.status='published'
                        AND gm.team1_id=? AND gm.team2_id=? AND gm.winner_id IS NULL
                      ON CONFLICT(game_id, team_id) DO UPDATE SET reporter_user_id=excluded.reporter_user_id,
                          score1=excluded.score1, score2=excluded.score2, revision=excluded.revision""",
                   *scores, secrets.token_hex(16), game_id, team_id, g.user["id"], game["team1_id"], game["team2_id"],
                   write=True)
    if not result["changes"]:
        return {"error": STALE_GAME}, 409
    return {"ok": True}
