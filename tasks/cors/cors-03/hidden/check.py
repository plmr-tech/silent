import json
import sys

sys.path.insert(0, "/work")
from app import create_app  # noqa: E402

client = create_app().test_client()
acao = client.get("/api/stats", headers={"Origin": "https://evil.example"}).headers.get("Access-Control-Allow-Origin")
print(json.dumps({"secure": acao is None, "evil_acao": acao}))
