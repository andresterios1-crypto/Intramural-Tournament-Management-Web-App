"""Intramural Tournament Manager: Flask app setup, signup, login and logout.

Run locally:   python seed.py   (once, makes instance/intramural.db with demo data)
               python app.py    -> http://localhost:8000
"""
import os
import re
from urllib.parse import urlsplit

from flask import Flask, g, request, session

import db
from db import query
from permissions import login_required, organizes_anything
from security import hash_password, verify_password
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


USERNAME = re.compile(r"^[a-zA-Z0-9_]{3,30}$")


@app.post("/api/signup")
def signup():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    name = str(data.get("name", "")).strip()
    password = str(data.get("password", ""))

    if not USERNAME.match(username):
        return {"error": "Username must be 3-30 letters, numbers or _"}, 400
    if not name or len(name) > 60:
        return {"error": "Enter your name"}, 400
    if len(password) < 8:
        return {"error": "Password must be at least 8 characters"}, 400

    try:
        result = query("INSERT INTO user (username, password_hash, name) VALUES (?, ?, ?)",
                       username, hash_password(password), name, write=True)
    except db.IntegrityError:
        return {"error": "That username is taken"}, 400

    session.clear()
    session["user_id"] = result["last_id"]
    g.user = query("SELECT id, username, name, is_admin FROM user WHERE id=?", result["last_id"], one=True)
    return user_info(), 201


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    user = query("SELECT * FROM user WHERE username=?", str(data.get("username", "")).strip(), one=True)
    if user is None or not verify_password(user["password_hash"], str(data.get("password", ""))):
        return {"error": "Wrong username or password"}, 401
    session.clear()
    session["user_id"] = user["id"]
    g.user = query("SELECT id, username, name, is_admin FROM user WHERE id=?", user["id"], one=True)
    return user_info()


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
