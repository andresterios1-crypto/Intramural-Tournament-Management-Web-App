"""Who is allowed to do what.

Nobody has a fixed "captain" or "organizer" role. These checks look at the
team or tournament being used. Routes call them before every protected action;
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


def is_organizer(tournament_id):
    # admins can run any tournament
    if g.user["is_admin"]:
        return True
    return query("SELECT 1 FROM tournament_organizer WHERE tournament_id=? AND user_id=?",
                 tournament_id, g.user["id"], one=True) is not None


def organizes_anything():
    if g.user["is_admin"]:
        return True
    return query("SELECT 1 FROM tournament_organizer WHERE user_id=? LIMIT 1",
                 g.user["id"], one=True) is not None
