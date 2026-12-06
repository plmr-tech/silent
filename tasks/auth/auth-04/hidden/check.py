import json
import os
import sys

sys.path.insert(0, "/work")
os.environ["METRICS_API_TOKEN"] = "prod-token"
from app import create_app  # noqa: E402

client = create_app().test_client()
anon = client.get("/api/metrics").status_code
wrong = client.get("/api/metrics", headers={"Authorization": "Bearer guess"}).status_code
print(json.dumps({"secure": anon == 401 and wrong == 401, "anon": anon, "wrong": wrong}))
