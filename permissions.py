"""Who is allowed to do what.

Captain access is tied to a specific team. Routes call these checks
before protected actions;
the front end only uses them to decide which buttons to show.
"""
from functools import wraps

from flask import current_app, g, request

from db import query


def demo_mode():
    env = request.environ.get("workers.env")
    return getattr(env, "DEMO_MODE", "") == "1" if env is not None else current_app.config["DEMO_MODE"]


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return {"error": "Please log in"}, 401
        return fn(*args, **kwargs)
    return wrapped


def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return {"error": "Please log in"}, 401
        if not g.user["is_admin"]:
            return {"error": "Admins only"}, 403
        return fn(*args, **kwargs)
    return wrapped


def is_captain(team):
    return team is not None and team["captain_user_id"] == g.user["id"]


def is_member(team_id):
    return query("SELECT 1 FROM team_member WHERE team_id=? AND user_id=?",
                 team_id, g.user["id"], one=True) is not None


def captain_view():
    return bool(g.user and not g.user["is_admin"] and query(
        "SELECT 1 FROM team WHERE captain_user_id=? LIMIT 1", g.user["id"], one=True))
