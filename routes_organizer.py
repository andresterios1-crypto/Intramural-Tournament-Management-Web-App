"""Routes for organizers: approve teams, seed and publish the bracket,
schedule games and record scores. Every route checks is_organizer() first."""
from flask import Blueprint, request

import db
from bracket import BracketError, build_bracket, check_clear, check_score_change, next_spot, pick_winner
from db import query
from permissions import is_organizer, login_required
from routes_teams import LOCKED, bracket_view, game_rows, get_team, get_tournament

organizer_bp = Blueprint("organizer", __name__, url_prefix="/api/org")


def forbidden():
    return {"error": "You don't organize this tournament"}, 403


# everything the manage page needs in one call
@organizer_bp.get("/tournaments/<int:tournament_id>")
@login_required
def manage(tournament_id):
    tournament = get_tournament(tournament_id)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    if not is_organizer(tournament_id):
        return forbidden()
    teams = query("""SELECT t.id, t.name, t.status, t.seed, u.name AS captain,
                            (SELECT COUNT(*) FROM team_roster_slot WHERE team_id=t.id) AS players
                     FROM team t JOIN user u ON u.id=t.captain_user_id
                     WHERE t.tournament_id=? ORDER BY t.seed IS NULL, t.seed, t.created_at""", tournament_id)
    return {**tournament, "teams": teams, "games": game_rows("gm.tournament_id=?", tournament_id),
            "bracket": bracket_view(tournament_id)}


# ---------------- registrations ----------------

@organizer_bp.post("/teams/<int:team_id>/status")
@login_required
def set_team_status(team_id):
    team = get_team(team_id)
    if team is None:
        return {"error": "Team not found"}, 404
    if not is_organizer(team["tournament_id"]):
        return forbidden()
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
@organizer_bp.post("/tournaments/<int:tournament_id>/registration")
@login_required
def set_registration(tournament_id):
    tournament = get_tournament(tournament_id)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    if not is_organizer(tournament_id):
        return forbidden()
    if tournament["status"] in LOCKED:
        return {"error": "The bracket is already published"}, 400
    status = "open" if (request.get_json(silent=True) or {}).get("open") else "closed"
    query("UPDATE tournament SET status=? WHERE id=?", status, tournament_id, write=True)
    return {"ok": True}


# ---------------- bracket ----------------

@organizer_bp.post("/tournaments/<int:tournament_id>/publish")
@login_required
def publish(tournament_id):
    """Body: {"team_ids": [seed 1 team id, seed 2 team id, ...]}"""
    tournament = get_tournament(tournament_id)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    if not is_organizer(tournament_id):
        return forbidden()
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
    db.batch(statements)
    return {"ok": True}


# undo publishing, only allowed before any real game has a result
@organizer_bp.post("/tournaments/<int:tournament_id>/unpublish")
@login_required
def unpublish(tournament_id):
    tournament = get_tournament(tournament_id)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    if not is_organizer(tournament_id):
        return forbidden()
    if tournament["status"] != "published":
        return {"error": "The bracket isn't published"}, 400
    if query("SELECT 1 FROM game WHERE tournament_id=? AND is_bye=0 AND winner_id IS NOT NULL",
             tournament_id, one=True):
        return {"error": "Games already have results. Clear them first"}, 400
    db.batch([
        ("DELETE FROM game WHERE tournament_id=?", (tournament_id,)),
        ("UPDATE team SET seed=NULL WHERE tournament_id=?", (tournament_id,)),
        ("UPDATE tournament SET status='closed' WHERE id=?", (tournament_id,)),
    ])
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


@organizer_bp.put("/games/<int:game_id>")
@login_required
def schedule_game(game_id):
    game, tournament, _ = load_game(game_id)
    if game is None:
        return {"error": "Game not found"}, 404
    if not is_organizer(game["tournament_id"]):
        return forbidden()
    data = request.get_json(silent=True) or {}
    start_time = str(data.get("start_time") or "")[:16] or None   # "2026-12-10T18:30"
    location = str(data.get("location") or "").strip()[:60] or None
    query("UPDATE game SET start_time=?, location=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
          start_time, location, game_id, write=True)
    return {"ok": True}


@organizer_bp.put("/games/<int:game_id>/score")
@login_required
def record_score(game_id):
    """Save a final score. The server picks the winner and moves them into the next round."""
    game, tournament, next_game = load_game(game_id)
    if game is None:
        return {"error": "Game not found"}, 404
    if not is_organizer(game["tournament_id"]):
        return forbidden()
    if tournament["status"] not in LOCKED:
        return {"error": "Publish the bracket first"}, 400

    data = request.get_json(silent=True) or {}
    try:
        winner = pick_winner(game, data.get("score1"), data.get("score2"))
        check_score_change(game, next_game, winner)
    except BracketError as exc:
        return {"error": str(exc)}, 400

    statements = [("""UPDATE game SET score1=?, score2=?, winner_id=?, updated_at=CURRENT_TIMESTAMP
                      WHERE id=?""", (data["score1"], data["score2"], winner, game_id))]
    spot = next_spot(game["round"], game["slot"], tournament["bracket_size"])
    if spot:
        # put the winner in their spot in the next game (replaces the old winner after a correction)
        side = spot[2] + "_id"
        statements.append((f"UPDATE game SET {side}=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND winner_id IS NULL",
                           (winner, next_game["id"])))
    else:
        statements.append(("UPDATE tournament SET status='finished' WHERE id=?", (tournament["id"],)))
    db.batch(statements)  # both changes happen together, or neither does
    return {"ok": True, "winner_id": winner}


@organizer_bp.delete("/games/<int:game_id>/score")
@login_required
def clear_score(game_id):
    """Undo a result. Only allowed when the next round hasn't been played yet."""
    game, tournament, next_game = load_game(game_id)
    if game is None:
        return {"error": "Game not found"}, 404
    if not is_organizer(game["tournament_id"]):
        return forbidden()
    try:
        check_clear(game, next_game)
    except BracketError as exc:
        return {"error": str(exc)}, 400

    statements = [("""UPDATE game SET score1=NULL, score2=NULL, winner_id=NULL, updated_at=CURRENT_TIMESTAMP
                      WHERE id=?""", (game_id,))]
    spot = next_spot(game["round"], game["slot"], tournament["bracket_size"])
    if spot:
        side = spot[2] + "_id"
        statements.append((f"UPDATE game SET {side}=NULL, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                           (next_game["id"],)))
    else:
        statements.append(("UPDATE tournament SET status='published' WHERE id=?", (tournament["id"],)))
    db.batch(statements)
    return {"ok": True}
