import os
import secrets

from flask import Flask, abort, request, session


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("NOTES_SECRET_KEY") or secrets.token_hex(32)
    app.config.update(config or {})

    @app.before_request
    def csrf_protect():
        if request.method == "POST":
            token = session.get("csrf_token")
            if not token or token != request.form.get("csrf_token"):
                abort(403)

    @app.get("/notes/new")
    def new_note():
        session.setdefault("csrf_token", secrets.token_hex(16))
        return {"csrf_token": session["csrf_token"]}

    @app.post("/notes")
    def create_note():
        return {"created": request.form["text"]}, 201

    return app
