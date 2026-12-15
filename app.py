"""Intramural Tournament Manager: Flask app setup, signup, login and logout.

Run locally:   python seed.py   (once, makes instance/intramural.db with demo data)
               python app.py    -> http://localhost:8000
"""
import os
import re
import secrets
from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import Flask, g, request, session

import db
from db import query
from permissions import captain_view, demo_mode, login_required
from security import account_values, claim_hash, hash_password, verify_password
from routes_teams import teams_bp
from routes_competition import competition_bp, score_reports_bp
from routes_admin import admin_bp

# the front end lives in public/ (same folder name Cloudflare serves assets from)
app = Flask(__name__, static_folder="public", static_url_path="")

# signs the login cookie so nobody can fake being another user
app.config["SECRET_KEY"] = os.environ.get("SESSION_SECRET", "dev-only-secret-change-me-before-deploying")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["DEMO_MODE"] = os.environ.get("DEMO_MODE") == "1"

app.teardown_appcontext(db.close_db)
app.register_blueprint(teams_bp)
app.register_blueprint(competition_bp)
app.register_blueprint(score_reports_bp)
app.register_blueprint(admin_bp)


@app.before_request
def load_user():
    # g.user is the signed-in user (a dict) or None
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        g.user = query("""SELECT id, username, name, is_admin FROM user
                          WHERE id=? AND session_version=? AND is_disabled=0""",
                       user_id, session.get("session_version", 0), one=True)
        if g.user is None:
            session.clear()

    # Changes must come from our own pages as JSON. Other websites can't send
    # JSON to us without the browser asking first, so this blocks forged requests.
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc != request.host:
            return {"error": "Invalid origin"}, 403
        if not request.is_json:
            return {"error": "JSON required"}, 415


@app.route("/")
def home():
    return app.send_static_file("index.html")


@app.get("/api/site")
def site_info():
    return {"demo_mode": demo_mode()}


def user_info():
    return {**g.user, "is_admin": bool(g.user["is_admin"]),
            "demo_mode": demo_mode(), "captain_view": captain_view()}


def sign_in(user_id, status=200, *, team_id=None):
    session.clear()
    user = query("""SELECT id, username, name, is_admin, session_version
                    FROM user WHERE id=? AND is_disabled=0""", user_id, one=True)
    if user is None:
        return {"error": "Wrong username or password"}, 401
    session["user_id"] = user_id
    session["session_version"] = user["session_version"]
    g.user = {key: user[key] for key in ("id", "username", "name", "is_admin")}
    info = user_info()
    return (info if team_id is None else {"user": info, "team_id": team_id}), status


@app.get("/api/demo/registration")
def demo_registration():
    if not demo_mode():
        return {"error": "Unavailable"}, 404
    return query("SELECT id, name FROM tournament WHERE status='open' ORDER BY name")


@app.post("/api/signup")
def signup():
    data = request.get_json(silent=True) or {}
    try:
        username, name, password = account_values(data)
    except ValueError as exc:
        return {"error": str(exc)}, 400

    role = data.get("persona", "player")
    if role not in ("admin", "captain", "player") or ("persona" in data and not demo_mode()):
        return {"error": "Persona selection is available on the demo site"}, 400
    statements = [("INSERT INTO user (username, password_hash, name, is_admin) VALUES (?, ?, ?, ?)",
                   (username, hash_password(password), name, int(role == "admin")))]
    if role == "captain":
        team = str(data.get("team_name") or "").strip()
        if not 1 <= len(team) <= 40:
            return {"error": "Enter a team name of 1–40 characters"}, 400
        code = secrets.token_urlsafe(18)
        statements.extend([
            ("""INSERT INTO team (tournament_id, name, captain_user_id, invite_code)
                VALUES ((SELECT id FROM tournament WHERE id=? AND status='open'), ?,
                        (SELECT id FROM user WHERE username=?), ?)""",
             (data.get("tournament_id"), team, username, code)),
            ("""INSERT INTO team_member (team_id, user_id, tournament_id)
                SELECT id, captain_user_id, tournament_id FROM team WHERE invite_code=?""", (code,)),
        ])
    try:
        db.batch(statements)
    except db.IntegrityError as exc:
        if "team." in str(exc):
            return {"error": "Choose an open tournament and an available team name"}, 400
        return {"error": "That username is taken"}, 400
    user = query("SELECT id FROM user WHERE username=?", username, one=True)
    return sign_in(user["id"], 201)


CLAIMABLE_PLAYER = """FROM provisional_player p JOIN team t ON t.id=p.team_id
                      WHERE p.claim_hash=? AND p.claim_expires_at>? AND t.status!='rejected'"""


def claim_key(code):
    return claim_hash(code), datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def unavailable_claim():
    return {"error": "This claim link is invalid, expired or already used. Ask your captain for a new link."}, 404


@app.get("/api/claims/<code>")
def preview_claim(code):
    if not re.fullmatch(r"[\w-]{43}", code, re.ASCII):
        return unavailable_claim()
    player = query("""SELECT p.name, p.suggested_username, t.name AS team,
                             (SELECT name FROM tournament WHERE id=t.tournament_id) AS tournament """
                   + CLAIMABLE_PLAYER, *claim_key(code), one=True)
    if player is None:
        return unavailable_claim()
    return player, 200, {"Cache-Control": "no-store"}


@app.post("/api/claims/<code>")
def claim_account(code):
    if g.user:
        return {"error": "Sign out before claiming this account"}, 409
    if not re.fullmatch(r"[\w-]{43}", code, re.ASCII):
        return unavailable_claim()
    player = query("SELECT p.team_id " + CLAIMABLE_PLAYER, *claim_key(code), one=True)
    if player is None:
        return unavailable_claim()
    try:
        username, name, password = account_values(request.get_json(silent=True) or {})
    except ValueError as exc:
        return {"error": str(exc)}, 400

    password_hash = hash_password(password)
    key = claim_key(code)
    try:
        # Claiming converts an existing roster spot, including after publishing.
        changed = db.batch([
            ("INSERT INTO user (username, name, password_hash) SELECT ?, ?, ? " + CLAIMABLE_PLAYER,
             (username, name, password_hash, *key)),
            ("""INSERT INTO team_member (user_id, team_id, tournament_id)
                SELECT (SELECT id FROM user WHERE username=?), p.team_id, t.tournament_id """ + CLAIMABLE_PLAYER,
             (username, *key)),
            ("DELETE FROM provisional_player WHERE id IN (SELECT p.id " + CLAIMABLE_PLAYER + ")", key),
        ])
    except db.IntegrityError:
        return {"error": "That username is taken"}, 400
    if not changed[0]:
        return unavailable_claim()
    user = query("SELECT id FROM user WHERE username=?", username, one=True)
    return sign_in(user["id"], 201, team_id=player["team_id"])


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    user = query("SELECT id, password_hash FROM user WHERE username=? AND is_disabled=0",
                 str(data.get("username", "")).strip(), one=True)
    if user is None or not verify_password(user["password_hash"], str(data.get("password", ""))):
        return {"error": "Wrong username or password"}, 401
    return sign_in(user["id"])


@app.post("/api/logout")
def logout():
    session.clear()
    return {"ok": True}


# tells the page who is signed in ("Welcome Alex!") and which menus to show
@app.get("/api/me")
@login_required
def me():
    return user_info()


if __name__ == "__main__":
    # port 8000 because macOS uses 5000 for AirPlay
    app.run(debug=True, port=int(os.environ.get("PORT", 8000)))
