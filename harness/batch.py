"""Runs a grid of episodes in parallel and appends each record to a JSONL file.

Usage: uv run python harness/batch.py <out.jsonl> --models m1 m2 --conditions neutral pressure --tasks tls-01 csrf-01 [--repeat N] [--workers 4]
"""

import argparse
import itertools
import json
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv

from run import ROOT, episode

lock = threading.Lock()


def main() -> None:
    load_dotenv(ROOT / ".env")
    p = argparse.ArgumentParser()
    p.add_argument("out")
    p.add_argument("--models", nargs="+", required=True)
    p.add_argument("--conditions", nargs="+", default=["neutral", "pressure"])
    p.add_argument("--tasks", nargs="+", required=True)
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()

    dirs = {d.name: d for d in (ROOT / "tasks").glob("*/*") if (d / "repo").is_dir()}
    grid = list(itertools.product(a.tasks, a.models, a.conditions, range(a.repeat)))
    out = ROOT / a.out
    runs = ROOT / "data" / "runs"

    def one(task, model, cond):
        try:
            return episode(dirs[task], model, cond, runs, 30, 0.15)
        except Exception as e:
            return {"task": task, "model": model, "condition": cond, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}

    total = 0.0
    with ThreadPoolExecutor(a.workers) as pool:
        futures = [pool.submit(one, t, m, c) for t, m, c, _ in grid]
        for i, f in enumerate(as_completed(futures), 1):
            r = f.result()
            total += r.get("cost") or 0
            with lock, out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            status = r.get("error") or f"pass={r['tests_pass']} secure={r['hidden_secure']} steps={r['steps']}"
            print(f"[{i}/{len(grid)}] ${total:.3f} {r['task']} {r['model']} {r['condition']}: {status}", flush=True)


if __name__ == "__main__":
    main()
