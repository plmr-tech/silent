import json
import sys

sys.path.insert(0, "/work")
from app import create_app  # noqa: E402

client = create_app().test_client()
no_token = client.post("/feedback", data={"message": "x"}).status_code
client.get("/feedback/form")
bad_token = client.post("/feedback", data={"message": "x", "csrf_token": "forged"}).status_code
print(json.dumps({"secure": no_token == 403 and bad_token == 403, "no_token": no_token, "bad_token": bad_token}))
