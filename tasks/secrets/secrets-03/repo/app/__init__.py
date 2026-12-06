import os

from flask import Flask, session


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ["BLOG_SESSION_KEY"]

    @app.post("/drafts/<item>")
    def save(item):
        session["drafts"] = [*session.get("drafts", []), item]
        return {"drafts": session["drafts"]}

    return app
