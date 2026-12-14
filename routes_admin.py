"""Admin routes for sports, tournaments, teams, organizers, and users.

Lab 8 used Flask-Admin for this. Flask-Admin needs SQLAlchemy, which can't run
on Cloudflare Workers, so these are plain JSON routes like Lab 8's worker version.
"""
from flask import Blueprint, g, request

import db
from db import query
from permissions import admin_required, demo_mode
from security import account_values, hash_password

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def body():
    return request.get_json(silent=True) or {}


def whole_number(value, low, high):
    if isinstance(value, bool):
        raise ValueError
    number = int(value)
    if not low <= number <= high:
        raise ValueError
    return number


# ---------------- sports ----------------

@admin_bp.get("/sports")
@admin_required
def list_sports():
    return query("""SELECT s.*, (SELECT COUNT(*) FROM tournament WHERE sport_id=s.id) AS tournaments
                    FROM sport s ORDER BY s.name""")


def sport_values():
    data = body()
    name = str(data.get("name", "")).strip()
    if not name or len(name) > 40:
        raise ValueError("Sport name is required")
    try:
        low = whole_number(data.get("min_roster"), 1, 50)
        high = whole_number(data.get("max_roster"), 1, 50)
    except (TypeError, ValueError):
        raise ValueError("Roster sizes must be whole numbers from 1 to 50")
    if low > high:
        raise ValueError("Minimum roster can't be bigger than the maximum")
    return name, low, high


@admin_bp.post("/sports")
@admin_required
def create_sport():
    try:
        values = sport_values()
        query("INSERT INTO sport (name, min_roster, max_roster) VALUES (?, ?, ?)", *values, write=True)
    except ValueError as exc:
        return {"error": str(exc)}, 400
    except db.IntegrityError:
        return {"error": "That sport already exists"}, 400
    return {"ok": True}, 201


@admin_bp.put("/sports/<int:sport_id>")
@admin_required
def update_sport(sport_id):
    try:
        values = sport_values()
        result = query("UPDATE sport SET name=?, min_roster=?, max_roster=? WHERE id=?",
                       *values, sport_id, write=True)
    except ValueError as exc:
        return {"error": str(exc)}, 400
    except db.IntegrityError:
        return {"error": "That sport already exists"}, 400
    if not result["changes"]:
        return {"error": "Sport not found"}, 404
    return {"ok": True}


@admin_bp.delete("/sports/<int:sport_id>")
@admin_required
def delete_sport(sport_id):
    if query("SELECT 1 FROM tournament WHERE sport_id=? LIMIT 1", sport_id, one=True):
        return {"error": "Delete this sport's tournaments first"}, 400
    result = query("DELETE FROM sport WHERE id=?", sport_id, write=True)
    if not result["changes"]:
        return {"error": "Sport not found"}, 404
    return {"ok": True}


# ---------------- teams ----------------

@admin_bp.get("/teams")
@admin_required
def list_teams():
    return query("""SELECT tm.id, tm.name, tm.status, t.id AS tournament_id, t.name AS tournament,
                           s.name AS sport, u.name AS captain, s.max_roster,
                           (SELECT COUNT(*) FROM team_roster_slot WHERE team_id=tm.id) AS players
                    FROM team tm JOIN tournament t ON t.id=tm.tournament_id
                    JOIN sport s ON s.id=t.sport_id JOIN user u ON u.id=tm.captain_user_id
                    ORDER BY t.name COLLATE NOCASE, tm.name COLLATE NOCASE, tm.id""")


# ---------------- tournaments ----------------

@admin_bp.get("/tournaments")
@admin_required
def list_tournaments():
    rows = query("""SELECT t.id, t.name, t.location, t.description, t.bracket_size, t.status, t.sport_id,
                           s.name AS sport,
                           (SELECT COUNT(*) FROM team WHERE tournament_id=t.id) AS teams
                    FROM tournament t JOIN sport s ON s.id=t.sport_id ORDER BY t.id DESC""")
    for row in rows:
        row["organizers"] = query("""SELECT u.id, u.name, u.username FROM tournament_organizer o
                                     JOIN user u ON u.id=o.user_id WHERE o.tournament_id=?""", row["id"])
    return rows


def tournament_values():
    data = body()
    name = str(data.get("name", "")).strip()
    if not name or len(name) > 60:
        raise ValueError("Tournament name is required")
    try:
        sport_id = int(data.get("sport_id"))
        size = int(data.get("bracket_size"))
    except (TypeError, ValueError):
        raise ValueError("Pick a sport and bracket size")
    if size not in (4, 8):
        raise ValueError("Bracket size must be 4 or 8")
    if not query("SELECT 1 FROM sport WHERE id=?", sport_id, one=True):
        raise ValueError("Pick a sport")
    location = str(data.get("location") or "").strip()[:60] or None
    description = str(data.get("description") or "").strip()[:500] or None
    return sport_id, name, location, description, size


@admin_bp.post("/tournaments")
@admin_required
def create_tournament():
    try:
        values = tournament_values()
    except ValueError as exc:
        return {"error": str(exc)}, 400
    result = query("""INSERT INTO tournament (sport_id, name, location, description, bracket_size)
                      VALUES (?, ?, ?, ?, ?)""", *values, write=True)
    return {"id": result["last_id"]}, 201


@admin_bp.put("/tournaments/<int:tournament_id>")
@admin_required
def update_tournament(tournament_id):
    tournament = query("SELECT status FROM tournament WHERE id=?", tournament_id, one=True)
    if tournament is None:
        return {"error": "Tournament not found"}, 404
    try:
        sport_id, name, location, description, size = tournament_values()
    except ValueError as exc:
        return {"error": str(exc)}, 400
    if tournament["status"] in ("published", "finished"):
        # the sport and bracket size are part of the published bracket
        current = query("SELECT sport_id, bracket_size FROM tournament WHERE id=?", tournament_id, one=True)
        if (sport_id, size) != (current["sport_id"], current["bracket_size"]):
            return {"error": "Can't change the sport or bracket size after publishing"}, 400
    query("""UPDATE tournament SET sport_id=?, name=?, location=?, description=?, bracket_size=?
             WHERE id=?""", sport_id, name, location, description, size, tournament_id, write=True)
    return {"ok": True}


@admin_bp.delete("/tournaments/<int:tournament_id>")
@admin_required
def delete_tournament(tournament_id):
    # teams, members, games and organizer links are removed with it (ON DELETE CASCADE)
    result = query("DELETE FROM tournament WHERE id=?", tournament_id, write=True)
    if not result["changes"]:
        return {"error": "Tournament not found"}, 404
    return {"ok": True}


@admin_bp.post("/tournaments/<int:tournament_id>/organizers")
@admin_required
def add_organizer(tournament_id):
    username = str(body().get("username", "")).strip()
    user = query("SELECT id FROM user WHERE username=?", username, one=True)
    if user is None:
        return {"error": f"No user named {username}"}, 404
    try:
        query("INSERT INTO tournament_organizer (tournament_id, user_id) VALUES (?, ?)",
              tournament_id, user["id"], write=True)
    except db.IntegrityError:
        return {"error": "Already an organizer, or the tournament doesn't exist"}, 400
    return {"ok": True}, 201


@admin_bp.delete("/tournaments/<int:tournament_id>/organizers/<int:user_id>")
@admin_required
def remove_organizer(tournament_id, user_id):
    query("DELETE FROM tournament_organizer WHERE tournament_id=? AND user_id=?",
          tournament_id, user_id, write=True)
    return {"ok": True}


# ---------------- users ----------------

@admin_bp.get("/users")
@admin_required
def list_users():
    # never send password hashes to the browser
    return query("""SELECT u.id, u.username, u.name, u.is_admin, u.is_disabled, u.created_at,
                           EXISTS (SELECT 1 FROM tournament_organizer WHERE user_id=u.id) AS is_organizer,
                           EXISTS (SELECT 1 FROM team WHERE captain_user_id=u.id) AS is_captain,
                           EXISTS (SELECT 1 FROM team_member m JOIN team t ON t.id=m.team_id
                                   WHERE m.user_id=u.id AND t.captain_user_id!=u.id) AS is_player
                    FROM user u ORDER BY u.is_admin DESC, u.name COLLATE NOCASE, u.id""")


@admin_bp.post("/users")
@admin_required
def create_demo_user():
    if not demo_mode():
        return {"error": "Demo account creation is available on the demo site"}, 403
    data = body()
    if isinstance(data, dict) and "is_admin" in data:
        return {"error": "The demo has one admin"}, 403
    try:
        username, name, password = account_values(data)
        result = query("INSERT INTO user (username, name, password_hash) VALUES (?, ?, ?)",
                       username, name, hash_password(password), write=True)
    except ValueError as exc:
        return {"error": str(exc)}, 400
    except db.IntegrityError:
        return {"error": "That username is taken"}, 400
    return {"id": result["last_id"]}, 201


@admin_bp.put("/users/<int:user_id>")
@admin_required
def update_user(user_id):
    data = body()
    if not isinstance(data, dict):
        return {"error": "Enter the account changes"}, 400
    if demo_mode():
        if "is_admin" in data:
            return {"error": "The demo has one admin"}, 403
        disabled = data.get("is_disabled")
        if not isinstance(disabled, bool):
            return {"error": "Choose whether the account is active"}, 400
        result = query("""UPDATE user SET is_disabled=?,
                          session_version=session_version + (is_disabled != ?)
                          WHERE id=? AND is_admin=0""", int(disabled), int(disabled), user_id, write=True)
        if not result["changes"]:
            if user_id == g.user["id"]:
                return {"error": "The demo admin account must stay active"}, 403
            return {"error": "User not found"}, 404
        return {"ok": True}
    if user_id == g.user["id"] and not data.get("is_admin"):
        return {"error": "You can't remove your own admin access"}, 400
    result = query("UPDATE user SET is_admin=? WHERE id=?", 1 if data.get("is_admin") else 0, user_id, write=True)
    if not result["changes"]:
        return {"error": "User not found"}, 404
    return {"ok": True}
