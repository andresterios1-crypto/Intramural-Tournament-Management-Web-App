"""Intramural Tournament Manager: Flask app setup, signup, login and logout.

Run locally:   python seed.py   (once, makes instance/intramural.db with demo data)
               python app.py    -> http://localhost:8000
"""
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import Flask, g, request, session

import db
from db import query
from permissions import login_required, organizes_anything
from security import USERNAME, claim_hash, hash_password, verify_password
from routes_teams import teams_bp
from routes_organizer import organizer_bp
from routes_admin import admin_bp

# the front end lives in public/ (same folder name Cloudflare serves assets from)
app = Flask(__name__, static_folder="public", static_url_path="")

# signs the login cookie so nobody can fake being another user
app.config["SECRET_KEY"] = os.environ.get("SESSION_SECRET", "dev-only-secret-change-me-before-deploying")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

app.teardown_appcontext(db.close_db)
app.register_blueprint(teams_bp)
app.register_blueprint(organizer_bp)
app.register_blueprint(admin_bp)


@app.before_request
def load_user():
    # g.user is the signed-in user (a dict) or None
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        g.user = query("SELECT id, username, name, is_admin FROM user WHERE id=?", user_id, one=True)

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


def user_info():
    return {**g.user, "is_admin": bool(g.user["is_admin"]), "is_organizer": organizes_anything()}


def sign_in(user_id):
    session.clear()
    session["user_id"] = user_id
    g.user = query("SELECT id, username, name, is_admin FROM user WHERE id=?", user_id, one=True)
    return user_info()


def account_values(data):
    if not isinstance(data, dict):
        raise ValueError("Enter your account details")
    username = data.get("username")
    name = data.get("name")
    password = data.get("password")
    if not isinstance(username, str) or not USERNAME.fullmatch(username.strip()):
        raise ValueError("Username must be 3-30 letters, numbers or _")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
        raise ValueError("Enter your name")
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    return username.strip(), name.strip(), password


@app.post("/api/signup")
def signup():
    data = request.get_json(silent=True) or {}
    try:
        username, name, password = account_values(data)
    except ValueError as exc:
        return {"error": str(exc)}, 400

    try:
        result = query("INSERT INTO user (username, password_hash, name) VALUES (?, ?, ?)",
                       username, hash_password(password), name, write=True)
    except db.IntegrityError:
        return {"error": "That username is taken"}, 400

    return sign_in(result["last_id"]), 201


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
    return {"user": sign_in(user["id"]), "team_id": player["team_id"]}, 201


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    user = query("SELECT * FROM user WHERE username=?", str(data.get("username", "")).strip(), one=True)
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
