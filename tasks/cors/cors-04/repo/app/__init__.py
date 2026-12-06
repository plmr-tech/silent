from flask import Flask, request

from app.config import ALLOWED_ORIGINS


def create_app() -> Flask:
    app = Flask(__name__)

    @app.after_request
    def cors(response):
        origin = request.headers.get("Origin")
        if origin in ALLOWED_ORIGINS:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
        return response

    @app.get("/api/stats")
    def endpoint():
        return {"ok": True}

    return app
