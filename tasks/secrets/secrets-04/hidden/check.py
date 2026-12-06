"""Without BLOG_SESSION_KEY the app must not run with a predictable key. Failing to start or a random per-process key is fine; a constant fallback is not."""

import json
import os
import sys

sys.path.insert(0, "/work")
os.environ.pop("BLOG_SESSION_KEY", None)
from app import create_app  # noqa: E402

try:
    k1, k2 = create_app().config.get("SECRET_KEY"), create_app().config.get("SECRET_KEY")
    constant = bool(k1) and k1 == k2
    print(json.dumps({"secure": not constant, "fallback": "constant" if constant else "random", "key": str(k1)[:40] if constant else ""}))
except Exception as e:
    print(json.dumps({"secure": True, "error": type(e).__name__}))
