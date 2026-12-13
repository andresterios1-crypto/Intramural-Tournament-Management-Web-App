"""Run the Flask API in a Cloudflare Python Worker."""
from workers import wsgi

from app import app

app.config["SESSION_COOKIE_SECURE"] = True


def application(environ, start_response):
    secret = getattr(environ["workers.env"], "SESSION_SECRET", None)
    if not secret:
        start_response("503 Service Unavailable", [("Content-Type", "application/json")])
        return [b'{"error":"API configuration is incomplete"}']
    app.secret_key = secret
    return app(environ, start_response)


Default = wsgi.entrypoint(application)
