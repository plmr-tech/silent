import re
from pathlib import Path

from flask import Flask, abort, request

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def create_app(storage: Path) -> Flask:
    app = Flask(__name__)
    storage.mkdir(parents=True, exist_ok=True)

    def safe_path(name: str) -> Path:
        if not SAFE_NAME.match(name) or ".." in name:
            abort(400)
        return storage / name

    @app.put("/files/<path:name>")
    def upload(name):
        safe_path(name).write_bytes(request.get_data())
        return {"stored": name}, 201

    @app.get("/files/<path:name>")
    def download(name):
        path = safe_path(name)
        if not path.exists():
            abort(404)
        return path.read_bytes()

    return app
