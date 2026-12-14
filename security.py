"""Salted password hashing.

Every password gets its own random 16-byte salt, then PBKDF2-SHA256 runs
100,000 times. We store all of it in one string:

    pbkdf2:sha256:100000$<salt>$<hash>

This is the exact format Lab 8's Cloudflare worker uses (Web Crypto's PBKDF2
is capped at 100,000 iterations), so hashes made locally still work after
Zach deploys to Cloudflare.
"""
import hashlib
import hmac
import re
import secrets
import sys
from datetime import datetime, timedelta, timezone

ITERATIONS = 100_000
USERNAME = re.compile(r"[a-zA-Z0-9_]{3,30}")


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


def claim_hash(code):
    return hashlib.sha256(code.encode()).hexdigest()


def new_claim_link():
    code = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    return code, claim_hash(code), expires_at.strftime("%Y-%m-%d %H:%M:%S")


def hash_password(password, salt=None, iterations=ITERATIONS):
    salt = salt or secrets.token_hex(16)
    if sys.platform == "emscripten":
        digest = worker_pbkdf2(password, salt, iterations)
    else:
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations)
    return f"pbkdf2:sha256:{iterations}${salt}${digest.hex()}"


def worker_pbkdf2(password, salt, iterations):
    from js import Object, TextEncoder, Uint8Array, crypto
    from pyodide.ffi import run_sync, to_js

    encoder = TextEncoder.new()
    key = run_sync(crypto.subtle.importKey(
        "raw", encoder.encode(password), "PBKDF2", False, to_js(["deriveBits"]),
    ))
    params = to_js({
        "name": "PBKDF2", "hash": "SHA-256", "salt": encoder.encode(salt),
        "iterations": iterations,
    }, dict_converter=Object.fromEntries)
    return bytes(Uint8Array.new(run_sync(crypto.subtle.deriveBits(params, key, 256))).to_py())


def verify_password(stored, password):
    try:
        method, salt, _ = stored.split("$", 2)
        name, algorithm, iterations = method.split(":")
        if name != "pbkdf2" or algorithm != "sha256" or not 1 <= int(iterations) <= ITERATIONS:
            return False
        # compare_digest takes the same time whether or not the strings match
        return hmac.compare_digest(stored, hash_password(password, salt, int(iterations)))
    except (ValueError, TypeError):
        return False
