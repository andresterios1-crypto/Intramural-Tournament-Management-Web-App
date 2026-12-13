"""Every database call in the app goes through query() and batch().

Locally they use SQLite. The deployed Worker uses its D1 binding.
"""
import os
import sys

from flask import g, request

if sys.platform != "emscripten":
    import sqlite3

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


def d1_binding():
    if sys.platform != "emscripten":
        return None
    env = request.environ.get("workers.env")
    return env.DB if env is not None else None


def d1_statement(binding, sql, args):
    statement = binding.prepare(sql)
    return statement.bind(*args) if args else statement


def d1_result(promise):
    from pyodide.ffi import JsException, run_sync

    try:
        return run_sync(promise)
    except JsException as exc:
        if "constraint failed" in str(exc).lower() or "SQLITE_CONSTRAINT" in str(exc):
            raise IntegrityError(str(exc)) from exc
        raise


def query(sql, *args, one=False, write=False):
    """Run one SQL statement.

    read:          query(sql, ...)            -> list of dicts
    read one row:  query(sql, ..., one=True)  -> dict or None
    write:         query(sql, ..., write=True)-> {"changes": rows changed, "last_id": new row id}
    """
    binding = d1_binding()
    if binding is not None:
        statement = d1_statement(binding, sql, args)
        if write:
            meta = d1_result(statement.run()).meta
            return {"changes": meta.changes, "last_id": meta.last_row_id}
        rows = d1_result(statement.all()).results
        return (rows[0] if rows else None) if one else rows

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
    binding = d1_binding()
    if binding is not None:
        prepared = [d1_statement(binding, sql, args) for sql, args in statements]
        if not prepared:
            return []
        results = d1_result(binding.batch(prepared))
        return [result.meta.changes for result in results]

    conn = get_db()
    try:
        with conn:
            return [conn.execute(sql, args).rowcount for sql, args in statements]
    except sqlite3.IntegrityError as exc:
        raise IntegrityError(str(exc)) from exc
