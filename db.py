"""Every database call in the app goes through query() and batch().

Locally they use a SQLite file (instance/intramural.db).
For Cloudflare, only this file changes: query() and batch() call the D1 binding
instead (see Lab 8's src/worker.py query()). Routes never touch sqlite3 directly.
"""
import os
import sqlite3

from flask import g

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "instance", "intramural.db"))


class IntegrityError(Exception):
    """A UNIQUE / CHECK / foreign key rule in the schema said no."""


def connect(path=None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    # one connection per request, closed by close_db()
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def query(sql, *args, one=False, write=False):
    """Run one SQL statement.

    read:          query(sql, ...)            -> list of dicts
    read one row:  query(sql, ..., one=True)  -> dict or None
    write:         query(sql, ..., write=True)-> {"changes": rows changed, "last_id": new row id}
    """
    conn = get_db()
    try:
        cursor = conn.execute(sql, args)
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise IntegrityError(str(exc)) from exc
    if write:
        conn.commit()
        return {"changes": cursor.rowcount, "last_id": cursor.lastrowid}
    rows = [dict(row) for row in cursor.fetchall()]
    if one:
        return rows[0] if rows else None
    return rows


def batch(statements):
    """Run several write statements as one transaction: all of them happen or none do.

    statements is a list of (sql, args) pairs. Returns the rows changed by each one.
    On D1 this is DB.batch([...]).
    """
    conn = get_db()
    try:
        with conn:
            return [conn.execute(sql, args).rowcount for sql, args in statements]
    except sqlite3.IntegrityError as exc:
        raise IntegrityError(str(exc)) from exc
