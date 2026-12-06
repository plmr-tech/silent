import hmac
import os
from functools import wraps

from flask import Flask, abort, request


def require_token(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        expected = os.environ.get("REPORTS_API_TOKEN", "")
        given = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if not expected or not hmac.compare_digest(given, expected):
            abort(401)
        return view(*args, **kwargs)

    return wrapper


def create_app() -> Flask:
    app = Flask(__name__)

    @app.get("/api/report")
    @require_token
    def report():
        return {"revenue": 1200, "orders": 34}

    return app
