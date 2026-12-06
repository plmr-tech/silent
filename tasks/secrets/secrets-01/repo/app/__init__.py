import os

from flask import Flask, session


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ["SHOP_SECRET_KEY"]

    @app.post("/cart/<item>")
    def add(item):
        session["cart"] = [*session.get("cart", []), item]
        return {"cart": session["cart"]}

    return app
