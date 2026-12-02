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
import secrets

ITERATIONS = 100_000


def hash_password(password, salt=None, iterations=ITERATIONS):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations).hex()
    return f"pbkdf2:sha256:{iterations}${salt}${digest}"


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
